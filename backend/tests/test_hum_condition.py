from types import SimpleNamespace

import numpy as np
import soundfile as sf

from app.services.hum_condition import write_guide


def test_wordless_condition_retains_melody_and_breaths_after_transposition(tmp_path):
    meta = dict(duration_sec=8, key="C Major", bpm=90,
                pitch_contour_hz=[220.]*40+[None]*20+[330.]*60+[220.]*40)
    d = SimpleNamespace(from_humming=True, band=SimpleNamespace(key="D Major",bpm=90))
    path=tmp_path/"guide.wav"
    assert write_guide(path,meta,d,90)
    samples,sr=sf.read(path)
    assert sr==48000 and samples.ndim==1 and len(samples)%(2*sr//5)==0
    sung,flat=np.split(samples,2)
    def frequency(track,index):
        block=track[index*sr:(index+1)*sr]
        return np.argmax(np.abs(np.fft.rfft(block*np.hanning(len(block)))))
    assert abs(frequency(sung,0)-247)<=1 and abs(frequency(sung,4)-370)<=1
    assert frequency(flat,0)==frequency(flat,4)
    for part in (sung,flat):
        assert part[int(2.25*sr):int(2.75*sr)].std() < 1e-5


def test_unusable_guide_is_skipped(tmp_path):
    d = SimpleNamespace(from_humming=True, band=None)
    for track in ([None]*160,[220.]*160, [None]*159+[320.],[]):
        assert not write_guide(tmp_path/"empty.wav",dict(duration_sec=8,pitch_contour_hz=track),d,90)
    assert not (tmp_path/"empty.wav").exists()
