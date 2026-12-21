"""Deterministic stereo demo renderer driven by the actual performance and style brief."""
from functools import lru_cache

import numpy as np

from app.schemas.blueprint import MusicDirection
from .audio_dsp import SAMPLE_RATE as SR
from .music_direction import MAJOR, MINOR, NOTES


def arranged_tracks(seconds: float, variant: str, bpm: float, key: str, plan: MusicDirection):
    beat = 60 / bpm
    count = round(seconds*SR)
    bed = np.zeros((count,2), dtype=np.float32)
    guide = np.zeros_like(bed)
    rich = variant == "ver_b"
    energy = plan.intensity
    instrument = plan.instrument
    name, mode = key.split()
    root = 48 + (NOTES.index(name[0]) + name.count('#') - name.count('b')) % 12
    scale = MINOR if mode.lower() == 'minor' else MAJOR
    random = np.random.default_rng(532)

    def degree(i):
        return root + scale[i%7] + 12*(i//7)

    @lru_cache(maxsize=128)
    def voice(kind, midi, length):
        t = np.arange(round(SR*length),dtype=np.float32)/SR
        hz = 440 * 2**((midi-69)/12)
        x = 2*np.pi*hz*t
        if kind == 'lead':
            x += .095*np.sin(2*np.pi*4.8*t)*np.minimum(t*3,1) - .65*np.exp(-24*t)
            color = plan.brightness
            wave = np.sin(x) + color*(.66*np.sin(2*x)+.27*np.sin(3*x)+.17*np.sin(4*x))
            wave *= (1-np.exp(-60*t))*(.8+.2*np.exp(-6*t))
        elif kind == 'pad':
            wave = (.65*np.sin(.998*x)+.5*np.sin(1.002*x)+.13*np.sin(2*x))*(1-np.exp(-4*t))
        elif kind == 'bass':
            wave = (np.sin(x)+.26*np.sin(2*x)) * np.exp(-t*1.35)
        elif kind == 'kick':
            wave = np.sin(2*np.pi*(49*t+2.2*(1-np.exp(-42*t)))) * np.exp(-15*t)
        elif kind == 'brush':
            noise = random.normal(size=len(t)).astype(np.float32)
            wave = np.diff(noise,prepend=noise[0]) * np.exp(-35*t)*.22
        elif kind in ('piano','jazz','retro','pop'):
            bell = .48 if kind == 'retro' else .31 if kind == 'pop' else .16
            wave = (np.sin(x+bell*np.sin(3*x)*np.exp(-3*t)) + .24*np.sin(2.001*x)*np.exp(-2*t)
                    + .1*np.sin(3.006*x)*np.exp(-6*t)) * np.exp(-1.55*t)
        else:
            color = {'folk':.52, 'nylon':.29, 'rock':.76}[kind]
            wave = (np.sin(x)+color*(.85*np.sin(2*x)+.52*np.sin(3*x)+.28*np.sin(5*x))*np.exp(-3*t))
            wave *= np.exp(-(1.75 if kind=='rock' else 2.8)*t)
            if kind == 'rock':
                wave = np.tanh(wave*1.4)
        release = .12 if kind == 'lead' else .2 if kind == 'pad' else .07
        return (wave*np.minimum(t*160,1)*np.minimum((length-t)/release,1)).astype(np.float32)

    def play(track, pos, kind, note, length, gain, pan=0):
        start = round(pos*beat*SR)
        if start >= count:
            return
        wave = voice(kind,note,round(length*beat,4))[:count-start]
        track[start:start+len(wave),0] += wave*(gain*(1-pan))
        track[start:start+len(wave),1] += wave*(gain*(1+pan))

    def density(pos):
        if seconds <= 30 or pos*beat < 30:
            return 1.
        return (.66, .82, 1., .74, 1., .65)[min(5,int((pos*beat-30)*6/(seconds-30)))]

    for bar in range(int(np.ceil(seconds/(beat*4)))):
        pos = bar * 4
        level = density(pos)
        chord = plan.progression[bar % len(plan.progression)]
        tones = [degree(chord+i) for i in (0,2,4,6)]
        bass = tones[0] - 12
        if bass >= 48:
            bass -= 12
        play(bed,pos,'bass',bass,2.7,.067*level)
        play(bed,pos+2,'bass',bass+(7 if bar%2 else 0),1.85,.048*level)
        if rich or instrument in ('retro','piano'):
            for j in (0,1,2):
                play(bed,pos,'pad',tones[j],4.15,.019*level, (-.5,.17,.53)[j])
        if instrument in ('rock','pop','jazz'):
            pattern = {'rock':(0,1.5,2,3.5),'pop':(0,.75,1.5,2.75,3.5),'jazz':(0,1.66,2.66)}[instrument]
            for index, offset in enumerate(pattern):
                for j,note in enumerate(tones[:4 if plan.swung else 3]):
                    play(bed,pos+offset+j*.018,instrument,note,1.36,.033*level,(-1)**index*.22)
        else:
            order = {'folk':(0,2,1,2,0,1,2,1), 'nylon':(0,1,2,1,0,2,1,2),
                     'piano':(0,2,1,2,0,2,1,2), 'retro':(0,1,2,3,2,1,2,1)}[instrument]
            for j,idx in enumerate(order):
                if instrument == 'piano' and j in (3,7):
                    continue
                note = tones[idx]+(12 if j in (3,6) and idx == 1 else 0)
                play(bed,pos+j/2,instrument,note,2.4,.066*level,.24*(-1)**j)
        drive = (energy+.16*rich)*level*(.7 if bar < 2 else 1)
        for offset in (0,2):
            play(bed,pos+offset,'kick',0,.52,.112*drive)
            play(bed,pos+offset+1,'brush',0,.39,.095*drive,-.13)
        if drive > .42:
            for offset in range(4):
                play(bed,pos+offset+(.66 if plan.swung else .5),'brush',0,.25,.04*drive,.42)

    # Keep the user's opening shape and relative note lengths. Develop a cadence and
    # a different response every other phrase. Never sample the source recording.
    pos = 0.
    phrase = 0
    while pos*beat < seconds:
        for index, (n, length) in enumerate(zip(plan.motif,plan.beats,strict=True)):
            level = density(pos)
            chord = plan.progression[int(pos//4)%len(plan.progression)]
            chord_notes = [degree(chord+i)+octave for i in (0,2,4) for octave in (-24,-12,0,12,24)]
            if index == len(plan.motif)-1 or (phrase%2 and index%3==1):
                n = min(chord_notes,key=lambda note:abs(note-(n+2 if phrase%2 else n-1)))
            if rich and index >= len(plan.motif)*.6:
                n = min(chord_notes,key=lambda note:abs(note-(n+3)))
            if level < .8 and n>58:
                n -= 12
            play(guide,pos,'lead',n,length*plan.legato,.14*(.87+.13*level))
            pos += length
        pos += .5 if rich else .25
        phrase += 1
    voice.cache_clear()
    for audio in (bed,guide):
        for delay, weight in ((.047,.105),(.089,.062),(.173,.035)):
            offset = round(delay*SR)
            audio[offset:] += audio[:-offset,::-1]*weight
        fade = min(round(.24*SR), count//2)
        audio[-fade:] *= np.linspace(1,0,fade,dtype=np.float32)[:,None]
    return bed,guide
