"""Mandarin cue alignment is driven by the recording, not by the lead sheet."""
import numpy as np
import pytest

from app.services import vocal_cues as vc
from app.services.providers import ProviderUnavailable


VERSE = ['海风穿过旧车站', '没人追着末班车']
CHORUS = ['走吧走吧', '天亮以前到我家']
BRIDGE = ['墙角的雨伞还没干']


def stem(spans, seconds=60):
    sound = np.zeros((seconds*44100, 2), dtype='float32')
    for a, b in spans:
        target = sound[round(a*44100):round(b*44100)]
        target[:] = (.12*np.sin(np.arange(len(target))*.03))[:, None]
    return sound


def check(meta, spans, texts, seconds=60):
    cues = meta['cues']
    assert 0 <= meta['offset'] <= seconds - 30
    assert [c['text'] for c in cues] == texts
    last = 0.
    for c, (start, end) in zip(cues, spans):
        assert last <= c['start'] < c['end'] <= seconds
        assert start-.75 <= c['start'] <= start+.15
        assert end-.15 <= c['end'] <= end+.75
        last = c['end']


def test_follow_late_chorus_reprise_and_homophones(monkeypatch):
    spans = [(3,6), (7,12), (25,27), (29,35), (38,42), (46,48), (49,54)]
    heard = ['海风穿过旧车站', '煤人追着末班车', '走把走吧', '天亮以前道我家',
             *BRIDGE, *CHORUS]
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: heard)
    meta = vc.locate(stem(spans), VERSE, CHORUS, BRIDGE)
    assert 22.5 <= meta['offset'] <= 24.9
    assert meta['approximate'] is False
    check(meta, spans, VERSE + CHORUS + BRIDGE + CHORUS)
    assert [c['section'] for c in meta['cues']] == ['verse']*2+['chorus']*2+['bridge']+['chorus']*2


def test_one_omitted_line_and_no_reprise(monkeypatch):
    heard = VERSE[:1]+CHORUS+BRIDGE
    spans = [(4,9), (12,15), (16,21), (31,37)]
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: heard)
    meta = vc.locate(stem(spans), VERSE, CHORUS, BRIDGE)
    check(meta, spans, heard)
    assert 9 <= meta['offset'] < 12


def test_connected_lines_and_mid_line_breath(monkeypatch):
    spans = [(4,6), (7,9), (11,14), (17,24)]
    heard = ['海风穿过', '旧车站', VERSE[1], ''.join(CHORUS)]
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: heard)
    meta = vc.locate(stem(spans), VERSE, CHORUS)
    cues = meta['cues']
    assert [c['text'] for c in cues] == VERSE + CHORUS
    assert cues[0]['start'] <= 4 and cues[0]['end'] >= 9
    assert 18.5 <= cues[2]['end'] <= 21
    assert cues[2]['end'] <= cues[3]['start'] and cues[3]['end'] >= 24
    assert meta['approximate']


def test_without_asr_respects_breaths_and_never_returns_interlude(monkeypatch):
    spans = [(0,3), (5,9), (17,20), (22,25), (45,48), (54,60)]
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: [])
    meta = vc.locate(stem(spans), VERSE, CHORUS)
    assert meta['approximate']
    check(meta, spans, VERSE+CHORUS+CHORUS)
    assert 14 <= meta['offset'] < 17


def test_continuous_vocals_use_bounded_approximate_windows(monkeypatch):
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: [])
    meta = vc.locate(stem([(7,44)]), VERSE, CHORUS)
    assert meta['approximate'] and len(meta['cues']) >= 4
    last = 0
    for cue in meta['cues']:
        assert last <= cue['start'] < cue['end'] <= 44.75
        assert .7 < cue['end']-cue['start'] < 12
        last = cue['end']


def test_silence_does_not_appear_as_a_lesson():
    with pytest.raises(ProviderUnavailable):
        vc.locate(stem([]), VERSE, CHORUS)


def test_no_asr_does_not_force_extra_chorus_when_four_phrases_are_present(monkeypatch):
    spans = [(4,7), (8,11), (22,25), (26,29)]
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: [])
    meta = vc.locate(stem(spans), VERSE, CHORUS)
    check(meta, spans, VERSE+CHORUS)


def test_repeated_wording_of_an_early_line_keeps_both_windows(monkeypatch):
    spans = [(4,7), (8,11), (12,15), (22,25), (26,29)]
    heard = [VERSE[0]]+VERSE+CHORUS
    monkeypatch.setattr(vc, '_decode', lambda audio, intervals: heard)
    meta = vc.locate(stem(spans), VERSE, CHORUS)
    check(meta, spans, heard)


def _preview_fixture():
    # Deliberately close onsets and a slight cue error at the bridge.
    bed = stem([(0,60)])*.6
    full = bed+stem([(6,14.85), (15.21,22), (23,31), (32,39.1), (39.46,47)])
    timing = dict(offset=13.8, approximate=True, cues=[
        dict(section='verse', start=6., end=15.),
        dict(section='chorus', start=15., end=22.5),
        dict(section='chorus', start=22.5, end=31.5),
        dict(section='chorus', start=31.5, end=39.36),
        dict(section='bridge', start=39.45, end=47.)])
    return full, bed, timing


def test_preview_uses_instrumental_margins_without_touching_chorus_or_source():
    full, bed, timing = _preview_fixture()
    full.setflags(write=False)
    bed.setflags(write=False)
    clip, offset = vc.preview(full, bed, timing)
    assert clip.shape == (30*44100, 2)
    assert clip.dtype == full.dtype and 11.5 < offset < 14
    assert not np.any(clip[[0,-1]])
    for a,b,origin in [(14,14.8,bed), (15.21,39.1,full), (39.48,40.5,bed)]:
        left, right = round(a*44100), round(b*44100)
        k = round(offset*44100)
        np.testing.assert_allclose(clip[left-k:right-k],origin[left:right],atol=1e-6)


def test_preview_is_bounded_without_reliable_cues():
    full, bed, _ = _preview_fixture()
    for requested, expected in [(-3., 0.), (48., 30.)]:
        clip, offset = vc.preview(full, bed, dict(offset=requested, cues=[]))
        assert offset == expected
        assert clip.shape == (30*44100, 2)
        left = round(expected*44100)
        np.testing.assert_array_equal(clip[44100:-44100],full[left+44100:left+29*44100])
        assert not np.shares_memory(clip, full)


def test_unrecognized_chorus_does_not_suppress_vocal_edges():
    full, bed, timing = _preview_fixture()
    timing['unverified_chorus']=True
    clip, offset = vc.preview(full, bed, timing)
    start=round(offset*44100)
    np.testing.assert_array_equal(clip[44100:29*44100],full[start+44100:start+29*44100])
