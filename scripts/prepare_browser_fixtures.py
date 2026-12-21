"""Create original synthetic audio for browser tests; never uses a real microphone."""
import av
import json
from pathlib import Path
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output' / 'playwright'
OUTPUT.mkdir(parents=True, exist_ok=True)
rate = 44100
for name, duration in [('fake-microphone', 20), ('valid-humming', 10), ('short-humming', 3), ('silent-humming', 10)]:
    t = np.arange(duration * rate) / rate
    samples = np.zeros_like(t) if name == 'silent-humming' else .22 * np.sin(2*np.pi*220*t) * (.8 + .2*np.cos(2*np.pi*2*t))
    sf.write(OUTPUT / f'{name}.wav', samples, rate, subtype='PCM_16')
# Native mock capture plays a continuous tone, unlike Chromium's brief beeps.
config = json.loads((ROOT / '.playwright/cli.config.json').read_text())
config['browser']['launchOptions']['args'] = [
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--use-file-for-fake-audio-capture=' + str(OUTPUT / 'fake-microphone.wav'),
]
config['browser']['contextOptions']['permissions'] = ['microphone']
config['outputDir'] = str(OUTPUT)
(OUTPUT / 'microphone.config.json').write_text(json.dumps(config, indent=2))
print(OUTPUT / 'microphone.config.json')

# An audio-only AAC/M4A, an MP3, and a renamed video to exercise file pickers.

def write_memo(name, container, codec, samples, include_video=False):
    with av.open(str(OUTPUT / name), "w", format=container) as output:
        stream = output.add_stream(codec, rate=rate)
        stream.codec_context.layout = 'mono'
        if include_video:
            video = output.add_stream("mpeg4", rate=1)
            video.codec_context.width = video.codec_context.height = 16
            frame = av.VideoFrame.from_ndarray(np.zeros((16, 16, 3), np.uint8), format='rgb24')
            for packet in [*video.encode(frame), *video.encode(None)]:
                output.mux(packet)
        for offset in range(0, len(samples), 1024):
            block = samples[offset:offset+1024].astype('float32')[None, :]
            audio = av.AudioFrame.from_ndarray(block, format='fltp', layout='mono')
            audio.sample_rate, audio.pts = rate, offset
            for packet in stream.encode(audio):
                output.mux(packet)
        for packet in stream.encode(None):
            output.mux(packet)

t = np.arange(rate * 20) / rate
memo = .23 * np.sin(2*np.pi*np.where(t < 10, 220, 330)*t)
write_memo("memo.m4a", "ipod", "aac", memo)
write_memo("memo.mp3", "mp3", "libmp3lame", memo[:10*rate])
write_memo("disguised.m4a", "mp4", "aac", memo[:10*rate], include_video=True)
