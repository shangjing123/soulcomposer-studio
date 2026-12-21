"""Local ACE-Step 1.5. The CLI processes run sequentially on unified memory."""
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from . import stem_separator
from .audio_dsp import SAMPLE_RATE as SR, master_audio, write_pcm24
from . import vocal_check
from .chorus import caption
from .gemini_lyrics import guard_media
from .providers import ProviderUnavailable

_device = Lock()
log = logging.getLogger("uvicorn.error")


class RejectedTake(ProviderUnavailable):
    """Resample this version after giving its sibling a chance to play."""


def read_render(path, seconds):
    try:
        info = sf.info(path)
        tolerance = 2.0 if seconds == 30 else .25
        if info.channels != 2 or info.samplerate != 48000 or abs(info.duration-seconds) > tolerance:
            raise ValueError
        samples, _ = sf.read(path, dtype="float32", always_2d=True)
        if not np.isfinite(samples).all() or samples.std() < 1e-5:
            raise ValueError
    except (OSError, RuntimeError, ValueError):
        raise ProviderUnavailable("ACE-Step 音频为空、声道或时长异常，请重新生成。") from None
    data = resample_poly(samples,147,160,axis=0)
    frames = round(seconds*SR)
    if abs(len(data)-frames) > .25*SR:
        # The LM stops on a musical boundary, sometimes a few 5 Hz codes early.
        # Fit the whole phrase to the preview without cutting off the last word.
        from pedalboard import time_stretch
        data = time_stretch(data.T.copy(), SR, stretch_factor=len(data)/frames).T
        if abs(len(data)-frames) > .25*SR:
            raise ProviderUnavailable("音乐片段无法适配试听长度，请重试。")
    return np.pad(data[:frames], ((0,max(0,frames-len(data))),(0,0)))


def lyrics_for(sections):
    return "\n\n".join("["+s.section_type+"]\n"+vocal_check.prepare_lines([line.text for line in s.lines]) for s in sections).strip()


def finish_hook(path, mix):
    mix[:441] *= np.linspace(0,1,441)[:,None]
    mix[-6615:] *= np.linspace(1,0,6615)[:,None]
    return write_pcm24(path, master_audio(mix))


class AceMusic:
    def __init__(self, settings, project):
        self.settings = settings
        self.project = project or {}
        self._guided_attempts = 0
        self.source = self.project.get("inspiration", {})
        self.arrangement_source = "ace-step" if settings.ace_instrumental else "sample"

    def request(self, bp, variant, *, sections=None, duration=30):
        clip = sections is None
        if clip:
            sections = [next(s for s in bp.lyrics_structured if s.section_type=="Chorus")]
        lyrics = lyrics_for(sections)
        desc = caption(bp, self.source, variant, clip=clip)
        guard_media(desc+"\n"+lyrics, self.source)
        key, scale = bp.persona_diagnosis.recommended_key.split()
        return dict(caption=desc, lyrics=lyrics, duration=duration, bpm=round(bp.persona_diagnosis.recommended_bpm),
                    keyscale=key+" "+scale.lower(), timesignature="4", vocal_language="zh",
                    output_format="wav32", inference_steps=8, guidance_scale=1.0, shift=3.0,
                    lm_temperature=.74, lm_cfg_scale=2.25,
                    use_cot_caption=False, seed=secrets.randbits(31), lm_seed=secrets.randbits(31))

    def _invoke(self, tool, path, *args, guide_strength=None):
        binary = self.settings.ace_bin_dir / tool
        env = None
        if guide_strength is not None:
            binary = self.settings.ace_guide_synth
            env = dict(os.environ, SC_GUIDE_MIX=str(guide_strength), SC_GUIDE_STEPS="5", SC_GUIDE_PAIR="1")
        cmd = [binary, "--models", self.settings.ace_models_dir,
               "--request", path, *args]
        launched = monotonic()
        try:
            # Both tools print input lyrics by default. Keep private material out of logs.
            subprocess.run(cmd, env=env, check=True, timeout=240, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log.info("%s runtime %.2fs", tool, monotonic()-launched)
        except (OSError, subprocess.SubprocessError):
            raise ProviderUnavailable(f"本机 {tool} 未能完成，请检查模型、可用内存和计算服务。未使用采样演示替代。") from None

    def _render(self, request, *, source=None, guide=None):
        with TemporaryDirectory(prefix="soulcomposer-") as tmp:
            path = Path(tmp)/"take.json"
            path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
            if source is None:
                self._invoke("ace-lm", path, "--max-seq", "1024")
                path = path.with_name("take0.json")
                # Only consume semantic codes. User controls survive LM enrichment unchanged.
                try:
                    codes = json.loads(path.read_text())["audio_codes"]
                    if not isinstance(codes, str) or not codes.strip():
                        raise ValueError
                except (OSError, ValueError, KeyError, TypeError):
                    raise ProviderUnavailable("ACE-Step 未生成有效的音乐编码，请重试。") from None
                request["audio_codes"] = codes
                path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
            args = ["--vae-chunk", "256", "--vae-overlap", "24"]
            if source is not None:
                args += ["--src-audio", str(source)]
            strength = None
            if guide is not None and source is None:
                from .hum_condition import write_guide
                direction, bpm, amount = guide
                pitch = Path(tmp)/"condition.wav"
                if write_guide(pitch, self.source.get("humming_metadata") or {}, direction, bpm):
                    strength = amount
                    request.update(task_type="cover", cover_noise_strength=0, audio_cover_strength=1)
                    path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
                    args += ["--src-audio", str(pitch)]
            if strength is not None:
                self._invoke("ace-synth",path,*args,guide_strength=strength)
            else:
                self._invoke("ace-synth", path, *args)
            return read_render(path.with_name(path.stem+"0.wav"), request["duration"])

    def _listen(self, candidate, lines, direction, bpm, match_hum, key, variant):
        from .hum_fit import fit_humming

        def check(x):
            heard = vocal_check.transcribe(x, self.settings.ace_models_dir.parent/"whisper-small.bin")
            return vocal_check.grade(lines, " ".join(row[2] for row in heard))

        # Separate just the length of the original phrase while ASR hears
        # the full chorus. Do not make the user wait for a second composition
        # when the first take is clear and only needs a small pitch correction.
        split = None
        with ThreadPoolExecutor(max_workers=1) as pool:
            if match_hum:
                split = pool.submit(stem_separator.separate, candidate[:16*SR])
            grade = check(candidate)
            extra = self.settings.ace_models_dir.parent/"paraformer"
            if (not grade.acceptable and self.settings.ace_check_zh
                    and (extra/"model.int8.onnx").is_file() and (extra/"tokens.txt").is_file()):
                # Score one independent transcript, never stitch together
                # isolated matching syllables from different passes.
                alternative = vocal_check.grade(lines, vocal_check.second_opinion(candidate, extra))
                if alternative.acceptable and alternative.coverage >= .70:
                    grade = alternative
        if not grade.acceptable and grade.coverage >= .25:
            # The band can mask consonants. Check the isolated performance
            # without a lyrics prompt before paying for another full render.
            if split:
                # Reuse the separated opening. Crossfade 500 ms of model
                # context to avoid introducing a transient into the second ASR.
                first, _ = split.result()
                join = len(first) - SR//2
                tail, _ = stem_separator.separate(candidate[join:])
                fade = np.linspace(0.,1.,SR//2,dtype=np.float32)[:,None]
                first[join:] += fade*(tail[:len(fade)]-first[join:])
                voice = np.concatenate([first, tail[len(fade):]])
                bed = candidate - voice
            else:
                voice, bed = stem_separator.separate(candidate)
            grade = check(voice)
        elif grade.acceptable and split:
            voice, bed = split.result()
        if not grade.acceptable:
            log.info("Chorus rejected: line coverage %.2f, tail %.2f, missing negations %d",
                     grade.coverage, grade.ending_score, len(grade.missing_negations))
            return None
        before = after = 0.
        if match_hum:
            opening, before, after = fit_humming(voice, bed, direction, bpm, key=key)
            if after > before:
                candidate[:len(opening)] = opening
        log.info("Chorus accepted: syllables %.2f, tail %.2f, opening %.3f -> %.3f",
                 grade.coverage, grade.ending_score, before, after)
        return candidate

    def generate_hook(self, directory, variant, bpm, *, blueprint):
        from .instrumental_hook import play_score, render_hook, _palette
        if self.arrangement_source == "sample":
            return render_hook(directory, variant, blueprint)

        from .band import performance, STYLES_EN
        from .cloud_arrangement import save_arrangement
        from .locked_score import locked_score
        score = locked_score(blueprint, self.project)
        draft, melody = play_score(variant, blueprint, locked=score)
        plan = blueprint.direction
        band = plan.band if plan and plan.band else _palette(plan.instrument if plan else "folk")
        take = band.a if variant == "ver_a" else band.b
        key = blueprint.persona_diagnosis.recommended_key
        style = STYLES_EN.get(plan.genre if plan else "", "folk ballad")
        colors = performance(take).replace("behind the solo vocal", "in the rhythm section")
        feel = ("Warm, intimate playing, soft attacks and a dynamic lift halfway." if variant=="ver_a"
                else "Open voicings and answering figures. Relaxed pocket, gradual crescendo.")
        caption_text = (f"Instrumental backing for a tender live {style}, {key}, {score.bpm:g} BPM, straight 4/4. "
                        f"{colors} {feel} Chords, one bar each: {' '.join(score.chord_names(key))}. "
                        "Play from beat one. End on a sustained tonic chord. Rhythm accompaniment only, "
                        "leave the middle register open. No vocals, no solos, no lead melody. "
                        "Organic and warm, natural transients and realistic dynamics.")
        request = dict(task_type="cover-nofsq", caption=caption_text, lyrics="[Instrumental]",
                       bpm=round(score.bpm), keyscale=key.split()[0]+" "+key.split()[1].lower(),
                       timesignature="4", duration=30, vocal_language="unknown", output_format="wav32",
                       seed=37205, inference_steps=8, guidance_scale=1., shift=3.,
                       audio_cover_strength=.375, cover_noise_strength=0.)
        with TemporaryDirectory(prefix="instrumental-") as tmp:
            src = Path(tmp)/"band.wav"
            # Keep room for the model to phrase the rhythm section. Saturate
            # only the reference so isolated drum hits do not set its level.
            sketch = np.tanh(draft*(.27/max(1e-6,float(draft.std()))))
            data = resample_poly(sketch, 160, 147, axis=0)
            sf.write(src, data*(.75/max(1e-6,float(np.abs(data).max()))),48000,subtype="PCM_24")
            with _device:
                backing = self._render(request, source=src)
                return save_arrangement(directory, variant, backing, melody)

    def _render_vocal_guide(self, directory, variant, bpm, *, blueprint):
        """Offline ACE diagnostics only. Never publish this output as a hook."""
        match_hum = variant == "ver_a" and blueprint.direction.from_humming
        start = monotonic()
        with _device:
            request = self.request(blueprint, variant)
            # A synthetic, wordless guide encodes transitions and silences.
            # Back off on later takes if the melody displaces sung words.
            synth = self.settings.ace_guide_synth
            if (match_hum and self._guided_attempts < 2 and synth and os.access(synth, os.X_OK)
                    and self.source.get("humming_metadata")):
                strength = (.35, .20)[self._guided_attempts]
                self._guided_attempts += 1
                candidate = self._render(request, guide=(blueprint.direction, bpm, strength))
                log.info("Chorus melody conditioning %.2f", strength)
            else:
                candidate = self._render(request)
            rendered = monotonic()
            if vocal_check.active_seconds(candidate) < 23:
                raise RejectedTake("演唱留白太长，请重试。")
            lines = request["lyrics"].splitlines()[1:]
            mix = self._listen(candidate, lines, blueprint.direction, bpm, match_hum,
                               blueprint.persona_diagnosis.recommended_key, variant)
            if mix is None:
                raise RejectedTake("未听清足够的副歌词，已拦下这次试听。请试试 4–6 句短歌词，或重新生成。")
        path = finish_hook(directory/f"vocal_guide_{variant}.wav", mix)
        log.info("Chorus %s: render ready %.2fs, total %.2fs",
                 variant, rendered-start, monotonic()-start)
        return path

    def generate_full(self, directory, variant, bpm, duration_sec, *, blueprint):
        """Outpaint both sides of the chosen performance, with overlapping context."""
        from .jobs import owned_media
        selected = next(v for v in self.project["hook_versions"] if v["version_id"]==variant)
        hook = owned_media(selected["hook_audio_url"], blueprint.project_id, self.settings)
        if abs(sf.info(hook).duration-30) > .01:
            raise ProviderUnavailable("选定副歌不完整，请重新生成。")
        if selected.get("arrangement_source")=="ace-step":
            stems = []
            for role in ("backing", "melody"):
                stem = hook.with_name(f"{role}_{variant}.wav")
                if stem.is_symlink() or not stem.is_file() or sf.info(stem).frames != 30*SR:
                    raise ProviderUnavailable("所选编曲缺少完整分轨，请重新生成试听。")
                track, rate = sf.read(stem, dtype="float32", always_2d=True)
                if rate != SR or track.shape != (30*SR,2):
                    raise ProviderUnavailable("所选编曲分轨格式异常。")
                stems.append(track)
        sections = blueprint.lyrics_structured
        cut = next(i for i,s in enumerate(sections) if s.section_type=="Chorus")
        before = self.request(blueprint, variant, sections=sections[:cut+1], duration=75)
        after = self.request(blueprint, variant, sections=sections[cut:], duration=105)
        before.update(task_type="repaint", repainting_start=-45.0)
        after.update(task_type="repaint", repainting_start=30.0, repainting_end=105.0)
        with _device:
            left = self._render(before, source=hook)
            right = self._render(after, source=hook)
            # Both sides have the same 30 s of VAE context. Crossfade within that overlap.
            fade = np.linspace(0,1,SR,dtype=np.float32)[:,None]
            center = (1-fade)*left[59*SR:60*SR] + fade*right[14*SR:15*SR]
            mix = np.concatenate((left[:59*SR], center, right[15*SR:]))
            del left, right
            if selected.get("instrumental"):
                from .instrumental_hook import play_score
                # The model's overlap can contain drift. Keep the exact approved
                # performance, with a short crossfade at each edit point.
                clip, _ = sf.read(hook, dtype="float32", always_2d=True)
                if selected.get("arrangement_source")=="ace-step":
                    backing, melody = stems
                else:
                    backing, melody = play_score(variant, blueprint)
                first = 45*SR
                segment = mix[first:first+len(clip)]
                gain = float(np.clip(segment.std()/clip.std(), .04, 4.))
                blend = np.ones((len(clip), 1), dtype=np.float32)
                edge = SR//25
                blend[:edge,0] = np.linspace(0, 1, edge)
                blend[-edge:] = blend[:edge][::-1]
                segment += blend*(gain*clip - segment)
                full = master_audio(mix)
                # Demucs identifies voices, not a piano/guitar melody. Route
                # those notes to the guide so a singer can mute them separately.
                return stem_separator.save_tracks(directory, full, score=(first, backing, melody, blend))
            return stem_separator.save_tracks(directory, master_audio(mix))
