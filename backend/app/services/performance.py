"""Playing details and space for the sampled band. Process each stem separately."""
from math import pi

import numpy as np
from pedalboard import Reverb
from scipy.signal import butter, sosfilt

from .audio_dsp import SAMPLE_RATE as SR
from .lyric_editor import line_timeline


def chorus_spans(blueprint, seconds):
    """Use the same section boundaries as the lyric editor and recording view."""
    if seconds <= 30:
        return ()
    sections = [section.model_dump() for section in blueprint.lyrics_structured]
    ids = {s["section_id"] for s in sections if s["section_type"] == "Chorus"}
    spans = {}
    for line in line_timeline(sections,seconds):
        if line.section_id in ids:
            span = spans.setdefault(line.section_id,[line.start_time_sec,line.end_time_sec])
            span[1] = line.end_time_sec
    return tuple(spans.values())


def arc_level(arc, time, beat, spans):
    """A hook blooms halfway through. Full arrangements peak at each chorus."""
    if arc == "restrained":
        return .25
    if not spans:
        if arc == "lift":
            # First whole bar at or just after twelve seconds.
            return 1.18 if time >= np.ceil(12/(4*beat))*4*beat-.001 else .015
        return min(1.,time/25)
    level = .06
    for start, end in spans:
        if time < start:
            if arc == "build":
                level = max(level,.73-(start-time)/32)
        elif time < end:
            return 1.18 if arc=="lift" else min(1.,.73+.4*(time-start)/(end-start))
        else:
            level = max(level,1.-(time-end)/(beat*4))
    return level


def fret_slide(track, time, interval, rng, acoustic):
    """Brief pitched scrape under a chord change, routed only to the bed."""
    # Neighboring chords often share a position. Leave those changes silent.
    if abs(interval)==1 and rng.random()<.66:
        return
    end = min(len(track),round((time-rng.uniform(.013,.042))*SR))
    count = min(end,round(SR*rng.uniform(.055,.113)))
    if count < 64:
        return
    x = np.arange(count)/count
    noise = rng.normal(size=count)
    filtered = sosfilt(butter(2,(950,6100),btype="bandpass",fs=SR,output="sos"),noise)
    # Friction on a wound string accelerates across the ridges before dying out.
    sweep = rng.uniform(940,1440)+rng.uniform(550,960)*np.sin(pi*x)+np.sign(interval)*710*(x-.5)
    phase = 2*pi*np.cumsum(sweep)/SR
    scrape = (.65*filtered+.35*np.sin(phase)+.14*np.sin(2*phase))*np.sin(pi*x)**1.5
    scrape *= (.008 if acoustic else .005)*rng.uniform(.60,1.10)
    track[end-count:end,0] += scrape*(1.16 if acoustic else .8)
    track[end-count:end,1] += scrape*(.84 if acoustic else 1.2)


def apply_space(track, space):
    if space=="dry":
        return
    if space=="tavern":
        # Dense, short, dark tail. Separate state for bed and melody.
        reverb = Reverb(room_size=.41, damping=.70, wet_level=.21, dry_level=0., width=.86)
        step = 4*SR
        for start in range(0,len(track),step):
            block = track[start:start+step]
            if len(block) <= 2:
                break
            block += reverb(np.ascontiguousarray(block.T),SR,reset=start==0).T
        taps = ((.013,.095,.055),(.031,.054,.105),(.044,.041,.038))
    else:
        # Outdoors, sparse reflections off two facades with no diffuse room tail.
        taps = ((.062,.045,.16),(.117,.105,.034))
    # Work backwards in chunks so every reflection uses the unchanged input.
    offsets = [(round(delay*SR), np.array([left,right],dtype=np.float32))
               for delay,left,right in taps]
    for end in range(len(track),0,-SR):
        start = max(0,end-SR)
        wet = np.zeros_like(track[start:end])
        for offset, gain in offsets:
            first = max(start,offset)
            if first<end:
                wet[first-start:] += track[first-offset:end-offset,::-1]*gain
        track[start:end] += wet
