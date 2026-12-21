import numpy as np
import pytest
import soundfile as sf

from app.services.rehearsal_master import make_master, shifted_key

SR = 44100


def test_transpose_keeps_the_scale():
    assert shifted_key('G major', -2) == 'F major'
    assert shifted_key('D# major', 1) == 'E major'
    with pytest.raises(ValueError):
        shifted_key('G major', 7)


def test_real_master_only_uses_confirmed_pcm_and_bed(tmp_path):
    t = np.arange(5*SR)/SR
    bed = tmp_path / 'bed.wav'
    sf.write(bed, np.column_stack([.11*np.sin(t*2*np.pi*k) for k in (98, 123)]), SR, subtype='PCM_24')
    raw = (.13*np.sin(t*2*np.pi*449.5)).astype('<f4')
    cues = [{'start':.2, 'end':2}, {'start':3,'end':4.8}]
    args = (bed, tmp_path/'mix', cues, 'G major', .35)
    with pytest.raises(ValueError):
        make_master(raw[:-1], *args)
    with pytest.raises(ValueError):
        make_master(np.r_[raw[:SR*3],np.zeros(SR*2,dtype='f4')], *args)
    report = make_master(raw,*args)
    assert report['regions']>0
    assert report['lufs']==pytest.approx(-14,abs=.1)
    assert report['peak']<=-1
    for file in ['master','vocal','bed']:
        info=sf.info(tmp_path/'mix'/f'{file}.wav')
        assert (info.samplerate,info.subtype,info.channels,info.frames)==(SR,'PCM_24',2,len(t))
    assert not (tmp_path/'mix'/'raw.wav').exists()


def test_delayed_guide_leak_is_flagged_but_unrelated_voice_is_not():
    from app.services.rehearsal_master import check_leak
    rnd=np.random.default_rng(124)
    guide=rnd.normal(size=SR*5).astype('f4')*.09
    bed=rnd.normal(size=SR*5).astype('f4')*.08
    dry=rnd.normal(size=SR*5).astype('f4')*.03
    cues=[{'start':.2,'end':2.3},{'start':2.6,'end':4.8}]
    assert check_leak(dry,guide+bed,bed,cues)==[]
    dry[:2*SR]+=np.roll(guide,2300)[:2*SR]*.35
    assert check_leak(dry,guide+bed,bed,cues)==[1]
