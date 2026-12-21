"""Signal-level tests use real rendered files and independent spectral measurements."""
import json
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfiltfilt

SR = 44100


@pytest.fixture
def dsp():
    from app.services import vocal_dsp
    return vocal_dsp


def tone(hz, rate=SR, seconds=2):
    t = np.arange(round(rate * seconds)) / rate
    return .2 * np.sin(2 * np.pi * hz * t)


def save(path, samples, rate=SR, subtype="PCM_24"):
    sf.write(path, samples, rate, subtype=subtype)
    return path


@pytest.fixture
def backing(tmp_path):
    # Unique left/right tones and changing envelope reveal exact source window.
    a = tone(98, seconds=4)
    b = tone(123, seconds=4)
    return save(tmp_path / "source.wav", np.column_stack([a, b]) * np.linspace(.2, .9, len(a))[:, None])


def mix(dsp, tmp, backing, samples, rate=SR, **kwargs):
    take = save(tmp / "take.wav", samples, rate, "FLOAT")
    return dsp.mix_vocal_take(take, backing, tmp / "result",
                              **({"key": "C Major", "mode": "chorus_30s",
                                  "start_sec": .5, "duration_sec": 2} | kwargs))


def freq(samples, band):
    # Interpolated DFT independent of production autocorrelation.
    x = samples * np.hanning(len(samples))
    mag = np.abs(np.fft.rfft(x))
    f = np.fft.rfftfreq(len(x), 1 / SR)
    i = np.argmax(np.where((f >= band[0]) & (f <= band[1]), mag, 0))
    a, b, c = np.log(mag[i - 1:i + 2] + 1e-18)
    return (i + .5 * (a - c) / (a - 2*b + c)) * SR / len(x)


def master(result):
    return sf.read(result["master_path"])[0][:, 0]


@pytest.mark.parametrize(("shift", "want"), [(6, 311.127), (-6, 155.563), (0, 220.)])
def test_transposition_keeps_frames_and_stereo_tuning(tmp_path, dsp, shift, want):
    raw = np.column_stack([tone(220), tone(330)])
    src = save(tmp_path / "a.wav", raw)
    dest = tmp_path / "b.wav"
    assert dsp.prepare_recording_backing(src, dest, shift) == dest
    info = sf.info(dest)
    assert (info.frames, info.samplerate, info.subtype, info.channels) == (88200, SR, "PCM_24", 2)
    actual, _ = sf.read(dest)
    if shift == 0:
        np.testing.assert_allclose(actual, raw, atol=1.3e-7)
    for channel, expected in enumerate([want, 1.5*want]):
        assert freq(actual[10000:-10000, channel], (100, 550)) == pytest.approx(expected, abs=.7)


@pytest.mark.parametrize("shift", [-7, 7, .5, True])
def test_reject_invalid_transposition(tmp_path, dsp, backing, shift):
    with pytest.raises(ValueError):
        dsp.prepare_recording_backing(backing, tmp_path / "b.wav", shift)


def test_never_overwrite_input(tmp_path, dsp, backing):
    before = backing.read_bytes()
    alias = tmp_path / "alias.wav"
    alias.symlink_to(backing)
    with pytest.raises(ValueError):
        dsp.prepare_recording_backing(backing, alias, 2)
    assert backing.read_bytes() == before


@pytest.mark.parametrize("preset", ["intimate_room", "warm_plate", "concert_hall"])
def test_release_files_metrics_window_and_voice(tmp_path, dsp, backing, preset):
    src, _ = sf.read(backing)
    result = mix(dsp, tmp_path, backing, tone(293.665, rate=32000), rate=32000,
                 reverb_preset=preset, pitch_correction_strength=0)
    json.dumps(result, allow_nan=False)
    for k in ["master_path", "instrumental_path", "processed_vocal_path"]:
        path = Path(result[k])
        assert path.parent == tmp_path / "result"
        info = sf.info(path)
        assert (info.frames, info.samplerate, info.subtype, info.channels) == (88200, SR, "PCM_24", 2)
    bed, _ = sf.read(result["instrumental_path"])
    np.testing.assert_array_equal(bed, src[22050:110250])
    stem, _ = sf.read(result["processed_vocal_path"])
    assert freq(stem[SR//2:-SR//2, 0], (270, 320)) == pytest.approx(293.665, abs=.3)
    data, _ = sf.read(result["master_path"])
    loudness = pyln.Meter(SR).integrated_loudness(data)
    peak = 20 * np.log10(np.max(np.abs(resample_poly(data, 4, 1, axis=0))))
    assert abs(loudness+14) < .11 and peak <= -1
    assert abs(result["metrics"]["integrated_lufs"] - loudness) < .01
    assert abs(result["metrics"]["true_peak_dbtp"] - peak) < .03
    assert freq(data[SR//2:-SR//2, 0], (260, 320)) == pytest.approx(293.665, abs=.3)
    assert result["processing"]["pitch_correction_status"] == "bypassed"
    assert result["processing"]["reverb_preset"] == preset
    # Stereo bed has disjoint left/right tones. A fitted common bed gain isolates
    # the centered voice, including its actual post-effects dynamics.
    gain = np.dot(data[:, 0]-data[:, 1], bed[:, 0]-bed[:, 1]) / np.sum((bed[:, 0]-bed[:, 1])**2)
    voice = data[:, 0] - gain * bed[:, 0]
    assert np.corrcoef(voice, stem[:, 0])[0, 1] > .9999
    ratio = 10 * np.log10(np.mean(voice**2) / np.mean((gain*bed)**2))
    assert ratio == pytest.approx(1.5, abs=.35)
    other = mix(dsp, tmp_path, backing, tone(392), reverb_preset=preset, pitch_correction_strength=0)
    assert freq(master(other)[SR//2:-SR//2], (360, 410)) == pytest.approx(392, abs=.3)


@pytest.mark.parametrize(("offset", "where"), [(130, .77), (-130, 1.03)])
def test_latency_moves_impulse_in_saved_mix(tmp_path, dsp, backing, offset, where):
    voice = tone(330) * .18
    voice[round(.9*SR)] += .8
    x = master(mix(dsp, tmp_path, backing, voice, latency_offset_ms=offset, pitch_correction_strength=0))
    hi = sosfiltfilt(butter(4, 7000, fs=SR, btype="highpass", output="sos"), x)
    # Ignore start/end transients.
    i = np.argmax(np.abs(hi[SR//4:-SR//4])) + SR//4
    assert i / SR == pytest.approx(where, abs=.002)


@pytest.mark.parametrize(("key", "hz", "want"), [("C Major", 451.59, 440), ("A♭ Minor", 452.90, 466.164)])
def test_partial_correction_of_stable_note(tmp_path, dsp, backing, key, hz, want):
    vals = []
    for strength in [0, .35]:
        result = mix(dsp, tmp_path, backing, tone(hz), key=key, pitch_correction_strength=strength)
        vals.append(freq(master(result)[SR//2:-SR//2], (420, 485)))
    assert vals[0] == pytest.approx(hz, abs=.3)
    before = 1200 * np.log2(vals[0] / want)
    after = 1200 * np.log2(vals[1] / want)
    assert after / before == pytest.approx(.65, abs=.13)


@pytest.mark.parametrize("contour", ["glide", "vibrato", "in_tune"])
def test_keeps_expressive_and_in_tune_contours(tmp_path, dsp, backing, contour):
    t = np.arange(2 * SR) / SR
    hz = {"glide": 320 + 82*t, "vibrato": 451 * 2**((42*np.sin(2*np.pi*5*t))/1200),
          "in_tune": np.full(len(t), 442.)}[contour]
    voice = .2*np.sin(2*np.pi*np.cumsum(hz)/SR)
    paths = []
    for strength in [0, .8]:
        paths.append(master(mix(dsp, tmp_path, backing, voice, pitch_correction_strength=strength)))
    for i in range(SR//3, len(t)-SR//3, SR//20):
        f0, f1 = [freq(p[i:i+SR//16], (280, 520)) for p in paths]
        assert abs(1200*np.log2(f0/f1)) < 6


@pytest.mark.parametrize("bad", ["silence", "dc", "noise", "nan", "empty", "garbage", "too_short", "channels", "rate"])
def test_reject_bad_capture(tmp_path, dsp, backing, bad):
    voice = tone(440)
    if bad == "silence": voice[:] = 0
    if bad == "dc": voice[:] = .3
    if bad == "noise": voice = np.random.default_rng(22).normal(0, .1, len(voice))
    if bad == "nan": voice[1000] = np.nan
    if bad == "empty": voice = voice[:0]
    if bad == "too_short": voice = voice[:int(1.74 * SR)]
    if bad == "channels": voice = np.tile(voice[:, None], (1, 3))
    path = save(tmp_path / "input.wav", voice, 4000 if bad == "rate" else SR, "FLOAT")
    if bad == "garbage": path.write_bytes(b"pretend")
    with pytest.raises(ValueError):
        dsp.mix_vocal_take(path, backing, tmp_path / "out", key="C Major", mode="full_song",
                           start_sec=.25, duration_sec=2)


def test_positive_delay_coverage_uses_samples_after_crop(tmp_path, dsp):
    length, delay = 30 * SR, 5 * SR
    bed = tone(123, seconds=30)
    backing = save(tmp_path / "bed.wav", np.column_stack([bed, bed]))
    # A different pitch in the cropped lead makes accidental reuse detectable.
    voice = np.r_[tone(440, seconds=5), tone(330, seconds=30)]

    def render(samples):
        return mix(dsp, tmp_path, backing, samples, start_sec=0, duration_sec=30,
                   latency_offset_ms=5000, pitch_correction_strength=0)

    with pytest.raises(ValueError, match="250"):
        render(voice[:length])
    with pytest.raises(ValueError, match="250"):
        render(voice[:length + delay - SR // 4 - 1])
    assert len(master(render(voice[:length + delay - SR // 4]))) == length
    result = render(voice)
    stem, _ = sf.read(result["processed_vocal_path"])
    assert len(stem) == length
    assert freq(stem[SR:2 * SR, 0], (250, 500)) == pytest.approx(330, abs=1)
    assert np.std(stem[-SR // 5:, 0]) > .02


@pytest.mark.parametrize("override", [{"start_sec": 2.01}, {"key": "C Dorian"}, {"mode": "unknown"},
                                      {"pitch_correction_strength": .81}, {"reverb_preset": "unknown"}])
def test_invalid_options(tmp_path, dsp, backing, override):
    with pytest.raises(ValueError):
        mix(dsp, tmp_path, backing, tone(440), **override)


def test_presets_change_actual_reverb_tail(tmp_path, dsp, backing):
    voice = tone(330, seconds=2)
    voice[SR:] = 0
    levels = []
    for preset in ("intimate_room", "warm_plate", "concert_hall"):
        result = mix(dsp, tmp_path, backing, voice, pitch_correction_strength=0, reverb_preset=preset)
        stem = sf.read(result["processed_vocal_path"])[0][:, 0]
        levels.append(np.sqrt(np.mean(stem[int(SR*1.15):int(SR*1.35)]**2)) /
                      np.sqrt(np.mean(stem[SR//3:SR//2]**2)))
    assert 0 < levels[0] < .95*levels[1] < .9*levels[2]


def test_dimensions_rejected_before_decoding_sparse_capture(tmp_path, dsp, backing):
    path = tmp_path / "long.wav"
    with sf.SoundFile(path, "w", 192000, 2, subtype="PCM_16") as f:
        # A sparse, silent file can expand into a very large float buffer.
        f.seek(192000*150)
        f.write(np.zeros((1, 2)))
    with pytest.raises(ValueError, match="范围"):
        dsp.mix_vocal_take(path, backing, tmp_path / "out", key="C Major", mode="full_song",
                           start_sec=0, duration_sec=2)


def test_stationary_noise_floor_reduced_without_erasing_note(dsp):
    x = np.random.default_rng(41).normal(0, .015, SR * 2).astype(np.float32)
    x[SR:] += tone(294, seconds=1)
    reduced = dsp._denoise(x)
    assert np.std(reduced[4000:36000]) < .85*np.std(x[4000:36000])
    assert np.std(reduced[SR+4000:-4000]) > .85*np.std(x[SR+4000:-4000])


@pytest.mark.parametrize("offset", [-250, 0], ids=["latency_lead", "capture_shortfall"])
def test_padding_preserves_room_noise_reduction(tmp_path, dsp, backing, offset):
    # Compare exactly the same recorded material, with/without 250 ms padding.
    x = np.random.default_rng(41).normal(0, .015, round(1.75*SR)).astype(np.float32)
    x[-SR:] += tone(294, seconds=1)

    def noise_to_note(duration, delay):
        result = mix(dsp, tmp_path, backing, x, duration_sec=duration, latency_offset_ms=delay,
                     pitch_correction_strength=0)
        stem = sf.read(result["processed_vocal_path"])[0][:, 0]
        i = round(max(-delay, 0) * SR / 1000)
        room = stem[i + SR//5:i + SR//2]
        note = stem[i + SR:i + 3*SR//2]
        # Normalization to the steady note cancels the take-specific balance gain.
        return np.std(room) / np.std(note)

    reference = noise_to_note(1.75, 0)
    padded = noise_to_note(2, offset)
    assert padded == pytest.approx(reference, rel=.12)


def test_browser_prealigned_pcm16_matches_negative_api_offset(tmp_path, dsp, backing):
    # Two encodings of one performance. The browser inserts the lead and sends
    # zero offset. Direct clients send the microphone samples and a signed delay.
    x = np.random.default_rng(41).normal(0, .015, 2*SR)
    x[SR:] += tone(294, seconds=1)
    lead = SR//4
    x[SR+SR//4] += .8  # marker must land at 1.5 s in both saved stems
    ratios = []
    for name, pcm, offset in [('direct', x, -250), ('browser', np.r_[np.zeros(lead), x[:-lead]], 0)]:
        raw = save(tmp_path / f'{name}.wav', pcm, subtype="PCM_16")
        result = dsp.mix_vocal_take(raw, backing, tmp_path/name, key='C Major', mode='full_song',
                                    start_sec=0, duration_sec=2, latency_offset_ms=offset)
        stem = sf.read(result['processed_vocal_path'])[0][:, 0]
        assert len(stem) == 2*SR
        hi = sosfiltfilt(butter(4, 7000, fs=SR, btype="highpass", output="sos"), stem)
        assert np.argmax(np.abs(hi[SR:]))/SR + 1 == pytest.approx(1.5, abs=.002)
        ratios.append(np.std(stem[SR//2:SR]) / np.std(stem[round(1.6*SR):round(1.9*SR)]))
    print('room / note RMS (direct, browser)', ratios)
    assert max(ratios) < .10  # both paths suppress the fixture's audible room bed
    assert ratios[1] == pytest.approx(ratios[0], rel=.12)


def test_no_noise_window_leaves_sparse_audio_intact(dsp):
    for sample in [0, .25]:
        voice = np.zeros(SR, dtype=np.float32)
        voice[::SR//4] = sample
        np.testing.assert_array_equal(dsp._denoise(voice), voice)
