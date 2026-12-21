"""Procedural, original note synthesis. Guide stem is a melody tone, not sung speech."""
from pathlib import Path
import numpy as np
from app.schemas.blueprint import PersonaBlueprint
from .arrangement import arranged_tracks
from .room_player import render_band
from .performance import chorus_spans
from .audio_dsp import SAMPLE_RATE, master_audio, write_pcm24


def synthesize_tracks(duration_sec: float, variant: str, bpm: float, blueprint: PersonaBlueprint | None = None) -> tuple[np.ndarray, np.ndarray]:
    if variant not in {"ver_a", "ver_b"} or not 40 <= bpm <= 240 or not 1 <= duration_sec <= 210:
        raise ValueError("无效的音频合成参数")
    if blueprint and blueprint.direction and blueprint.direction.motif:
        args = (duration_sec, variant, bpm, blueprint.persona_diagnosis.recommended_key, blueprint.direction)
        if blueprint.direction.band:
            return render_band(*args, spans=chorus_spans(blueprint, duration_sec))
        return arranged_tracks(*args)
    size = round(duration_sec * SAMPLE_RATE)
    instrumental = np.zeros((size, 2), dtype=np.float32)
    melody = np.zeros((size, 2), dtype=np.float32)
    beat = 60 / bpm
    chords = [(196, 246.94, 293.66), (146.83, 185.0, 220.0), (164.81, 196, 246.94), (130.81, 164.81, 196)]
    notes = [392, 440, 493.88, 440, 392, 329.63, 293.66, 329.63]
    if variant == "ver_b":
        chords = [chords[i] for i in [0, 2, 3, 1]]
        notes = [493.88, 440, 392, 329.63, 392, 440, 293.66, 392]
    for i, onset in enumerate(np.arange(0, duration_sec, beat / 2)):
        start = round(onset * SAMPLE_RATE)
        count = min(size - start, round(beat * 3 * SAMPLE_RATE))
        t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
        freq = chords[(i // 8) % 4][i % 3]
        envelope = (1 - np.exp(-t * 65)) * np.exp(-t * 2.2)
        wave = (np.sin(2*np.pi*freq*t) + .32*np.sin(2*np.pi*freq*2*t) + .10*np.sin(2*np.pi*freq*3*t)) * envelope * .11
        pan = .15 if i % 2 else -.15
        instrumental[start:start+count, 0] += wave * (1-pan)
        instrumental[start:start+count, 1] += wave * (1+pan)
    for i, onset in enumerate(np.arange(0, duration_sec, beat)):
        start = round(onset * SAMPLE_RATE)
        count = min(size - start, round(beat * .9 * SAMPLE_RATE))
        t = np.arange(count, dtype=np.float32) / SAMPLE_RATE
        envelope = np.minimum(t / .08, 1) * np.minimum((count / SAMPLE_RATE - t) / .13, 1)
        phase = 2*np.pi*notes[i % len(notes)]*t + .014*np.sin(2*np.pi*4.5*t)
        tone = (np.sin(phase) + .18*np.sin(2*phase)) * envelope * .095
        melody[start:start+count] += tone[:, None]
    if variant == "ver_b":
        # Soft low sustained texture, generated from oscillators, not extracted vocals.
        t = np.arange(size, dtype=np.float32) / SAMPLE_RATE
        pad = .024 * np.sin(2*np.pi*98*t) * (0.8 + .2*np.sin(2*np.pi*.12*t))
        instrumental += pad[:, None]
    fade = min(round(.25 * SAMPLE_RATE), size // 2)
    for signal in [instrumental, melody]:
        signal[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)[:, None]
        signal[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
    return instrumental, melody


class MockMusicProvider:
    def generate_hook(self, directory: Path, variant: str, bpm: float, *, blueprint: PersonaBlueprint | None = None) -> Path:
        if blueprint is not None:
            from .instrumental_hook import render_hook
            return render_hook(directory, variant, blueprint)
        accompaniment, guide = synthesize_tracks(30.0, variant, bpm)
        mix = accompaniment + guide * 10 ** (1.5 / 20)
        return write_pcm24(directory / f"hook_{variant}.wav", master_audio(mix))

    def generate_full(self, directory: Path, variant: str, bpm: float, duration_sec: float, *, blueprint: PersonaBlueprint | None = None) -> dict[str, Path]:
        accompaniment, guide = synthesize_tracks(duration_sec, variant, bpm, blueprint)
        mix = master_audio(accompaniment + guide * 10 ** (1.5 / 20))
        return {
            "full_mix": write_pcm24(directory / "full_mix.wav", mix),
            "guide_vocal": write_pcm24(directory / "guide_vocal.wav", guide),
            "instrumental": write_pcm24(directory / "instrumental.wav", master_audio(accompaniment)),
        }
