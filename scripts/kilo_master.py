"""Prepare the shared F93 score or master two saved Kilo arrangements. No network."""
import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from kilo_audition import BASE, ROOT
from app.services.audio_dsp import master_audio, write_pcm24, audio_metrics
from app.services.kilo_lyria import patch_window
from app.services.preview_audio import save_preview

PIANO = ROOT/'output/chorus/suno/Piano-F93.wav'
CHORUS = 6*240/93
OUT = ROOT/'output/chorus/lyria-kilo'
RATE = 44100


def piano():
    lead,s = sf.read(PIANO,always_2d=True)
    if s!=RATE or lead.shape!=(30*s,2):
        raise ValueError('Unexpected F93 source')
    return lead


def prepare():
    from io import BytesIO
    wav = BytesIO()
    # Six pickup bars give the model a full-length source, then the complete refrain.
    mono = resample_poly(piano().mean(axis=1),80,147)
    x=mono*.78/np.max(abs(mono))
    quantized=BytesIO()
    sf.write(quantized,x,24000,format="WAV",subtype="PCM_16")
    x,_=sf.read(BytesIO(quantized.getvalue()))
    pre=x[:round(CHORUS*24000)].copy()
    pre[-24000:]*=np.linspace(1,0,24000)
    sf.write(wav,np.r_[pre,x],24000,format='WAV',subtype='PCM_16')
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=BASE/'guide.wav'
    if path.exists() and path.read_bytes()!=wav.getvalue():
        raise ValueError('Different guide already exists')
    path.write_bytes(wav.getvalue())


def source(side):
    x,s=sf.read(BASE/(side+'.audio'),always_2d=True)
    if s!=48000 or x.shape[1]!=2 or len(x)<(CHORUS+30)*s or not np.isfinite(x).all():
        raise ValueError('Expected a complete 48 kHz stereo arrangement')
    return x


def extract(x):
    # Onset alignment checked on both decoded arrangements, including MP3 padding.
    offset=round(CHORUS*48000)+2257
    return resample_poly(x[offset:offset+30*48000],147,160,axis=0)


def mix(band,guide,relative_db):
    # Keep the same original 38 attacks in both takes. Avoid doubling the bass.
    lead=guide * (band.std()/guide.std())*10**(relative_db/20)
    x=band+lead
    x[:352]*=np.sin(np.linspace(0,np.pi/2,352))[:,None]
    x[-2*RATE:]*=np.cos(np.linspace(0,np.pi/2,2*RATE))[:,None]**2
    return master_audio(x)


def render():
    from app.services.arrangement_mix import _check_instrumental
    import torch
    torch.set_num_threads(4)
    OUT.mkdir(exist_ok=True,parents=True)
    a,b=source('A'),source('B')
    modified,metrics=patch_window(b,source('edit'),48000,26,34)
    print('cloud edit',metrics,flush=True)
    summary={'edit':metrics,'takes':{}}
    for side,raw,relative_db in [('A',a,-8),('B',modified,-8)]:
        bed=extract(raw)
        _check_instrumental(bed.astype('float32'))
        print('vocal screen passed',side,flush=True)
        path=OUT/('hook_ver_'+side.lower()+'.wav')
        write_pcm24(path,mix(bed,piano(),relative_db))
        take=audio_metrics(path)
        save_preview(path)
        if not path.with_suffix('.preview.json').exists():
            raise RuntimeError('AAC unavailable')
        print(side,take,flush=True)
        summary['takes'][side]=take
    (OUT/'report.json').write_text(json.dumps(summary,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=('prepare','master'))
    if parser.parse_args().action=='prepare':
        prepare()
    else:
        render()
