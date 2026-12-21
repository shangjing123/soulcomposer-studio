"""Exercise Phase 4 in Chrome against the running production-sized local stack."""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pyloudnorm
import soundfile as sf
from PIL import Image
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output/playwright/phase4'
RATE = 44100
RELEASE_FILES = [
    '01_正式母带_Master_44.1kHz_24bit.wav',
    '02_纯伴奏分轨_Instrumental.wav',
    '03_动态滚动歌词_Lyrics.lrc',
    '04_专辑高清封面_3000x3000_无文字版.jpg',
    '05_网易云音乐人原创过审填报指南.md',
    '06_网易云置顶乐评与制作手记.md',
]


def fixtures():
    directory = OUTPUT / 'fixtures'
    directory.mkdir(parents=True, exist_ok=True)
    # A-major scale tones with controlled pitch drift for the +2 semitone
    # prepared A-major bed in the seeded G-major project.
    scale = [57, 59, 61, 62, 64, 66, 68, 69]
    for filename, duration, rotation in [('vocal-30', 30, 0), ('retake-30', 30, 3), ('vocal-180', 180, 0)]:
        t = np.arange(RATE * duration, dtype=np.float64) / RATE
        midi = np.asarray(scale)[((t / 2).astype(np.int32) + rotation) % len(scale)]
        hz = 440 * 2 ** ((midi - 69 + .37 + .09 * np.sin(2 * np.pi * 5.2 * t)) / 12)
        phase = np.cumsum(hz * (2 * np.pi / RATE))
        voice = np.sin(phase) + .29 * np.sin(2 * phase) + .12 * np.sin(3 * phase)
        envelope = np.minimum(1, np.minimum(t % 2, 2 - t % 2) / .08)
        samples = .16 * voice * envelope
        samples[t % 8 > 7.7] = 0
        sf.write(directory / (filename + '.wav'), samples, RATE, subtype='PCM_16')
    sf.write(directory / 'silence-180.wav', np.zeros(RATE * 180, dtype=np.float32), RATE, subtype='PCM_16')
    (directory / 'recipe.json').write_text(json.dumps({
        'source': 'independent synthetic test signal, no human performer',
        'format': '44100 Hz PCM16 mono WAV',
        'notes': scale, 'detune_cents': 37, 'vibrato_cents': 9, 'vibrato_hz': 5.2,
        'retake_start_scale_index': 3, 'oscillator_capture_hz': 220,
    }, indent=2) + '\n')


def cli(session, name, *args):
    result = subprocess.run([str(ROOT / 'scripts/playwright.sh'), f'-s={session}', *args],
                            cwd=ROOT, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=480)
    (OUTPUT / f'{name}.log').write_text(result.stdout)
    if result.returncode or '### Error' in result.stdout:
        raise RuntimeError(f'{name}: {result.stdout[-2400:]}')
    return result.stdout


def browser_case(name, url, script):
    session = f'phase4-{name}-{os.getpid()}'
    config = OUTPUT / 'chrome.json'
    cli(session, name + '-open', 'open', url, '--config', str(config))
    try:
        result = cli(session, name, 'run-code', '--filename', str(ROOT / 'scripts' / script))
        payload = result.split('### Result\n', 1)[1].split('\n### ', 1)[0]
        evidence = json.loads(payload)
        (OUTPUT / f'{name}.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
        print(name + ': PASS', flush=True)
        return evidence
    except Exception:
        try:
            cli(session, name + '-failure-snapshot', 'snapshot')
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        raise
    finally:
        cli(session, name + '-close', 'close')


def check_wav(contents, seconds, master=False):
    with sf.SoundFile(io.BytesIO(contents)) as wav:
        assert (wav.format, wav.subtype, wav.channels, wav.samplerate) == ('WAV', 'PCM_24', 2, RATE)
        assert wav.frames == RATE * seconds
        samples = wav.read(dtype='float32')
    assert np.isfinite(samples).all() and np.max(np.abs(samples)) > .005
    data = {'duration_sec': seconds, 'frames': len(samples), 'format': 'WAV PCM_24 44100 Hz stereo',
            'sha256': hashlib.sha256(contents).hexdigest()}
    if master:
        lufs = pyloudnorm.Meter(RATE).integrated_loudness(samples.astype(np.float64))
        peak = 20 * np.log10(np.max(np.abs(resample_poly(samples, 4, 1, axis=0))))
        assert abs(lufs + 14) <= .2 and peak <= -1
        data.update(integrated_lufs=lufs, true_peak_dbtp=float(peak))
    return data


def check_zip(run, client):
    record = run['full']
    with zipfile.ZipFile(ROOT / run['zipPath']) as archive:
        paths = archive.namelist()
        assert len(paths) == 6 and [Path(path).name for path in paths] == RELEASE_FILES
        assert len({Path(path).parent for path in paths}) == 1 and archive.testzip() is None
        master, instrumental, lrc, image, guide, notes = [archive.read(path) for path in paths]
    data = {'entries': paths, 'master': check_wav(master, 180, master=True),
            'instrumental': check_wav(instrumental, 180)}
    assert master == client.get(record['master_url']).raise_for_status().content
    assert instrumental == client.get(record['backing_url']).raise_for_status().content
    assert instrumental != client.get(record['source_instrumental_url']).raise_for_status().content
    assert image == client.get(run['cover']).raise_for_status().content
    with Image.open(io.BytesIO(image)) as cover:
        assert (cover.format, cover.mode, cover.size) == ('JPEG', 'RGB', (3000, 3000))
        cover.load()
    lines = lrc.decode('utf-8').splitlines()
    assert re.fullmatch(r'\[ti:[^\]]+\]', lines[0]) and lines[1] == '[ar:验收测试音源]'
    matches = [re.fullmatch(r'\[(\d{2}):([0-5]\d)\.(\d{3})\]\S.*', line) for line in lines[2:]]
    assert all(matches)
    milliseconds = [int(m[1]) * 60000 + int(m[2]) * 1000 + int(m[3]) for m in matches]
    assert milliseconds == [round(t * 1000) for t in run['timings']]
    assert len(milliseconds) == len(set(milliseconds)) and milliseconds == sorted(milliseconds)
    assert 0 <= milliseconds[0] < milliseconds[-1] < 180000
    provenance = guide.decode('utf-8') + notes.decode('utf-8')
    assert all(value in provenance for value in ['manual', '逐句人工确认', 'Mock', record['key']])
    return {**data, 'cover': 'JPEG RGB 3000×3000', 'timings_ms': milliseconds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-url', default='http://127.0.0.1:8001')
    parser.add_argument('--web-url', default='http://127.0.0.1:3000')
    parser.add_argument('--lan-url', required=True, help='Insecure LAN HTTP URL of the same production frontend')
    parser.add_argument('--resume-lan', action='store_true', help='Resume after desktop release only before the first LAN project mutation')
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if not args.resume_lan:
        fixtures()
        launch = ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
                  '--autoplay-policy=no-user-gesture-required',
                  '--use-file-for-fake-audio-capture=' + str(OUTPUT / 'fixtures/vocal-30.wav')]
        (OUTPUT / 'chrome.json').write_text(json.dumps({
            'browser': {'browserName': 'chromium', 'isolated': True,
                        'launchOptions': {'headless': True, 'channel': 'chrome', 'args': launch},
                        'contextOptions': {'viewport': {'width': 1440, 'height': 1050}}},
            'outputDir': str(OUTPUT), 'outputMode': 'file',
        }))
        seed = subprocess.run([sys.executable, str(ROOT / 'scripts/demo.py'), '--base-url', args.api_url,
                               '--output', str(OUTPUT / 'demo')], cwd=ROOT, text=True,
                              capture_output=True, timeout=240)
        (OUTPUT / 'seed.log').write_text(seed.stdout + seed.stderr)
        seed.check_returncode()
    baseline = json.loads((OUTPUT / 'demo/api-evidence.json').read_text())
    pid = baseline['project_id']
    native = baseline['full_assets']['instrumental_url']
    with zipfile.ZipFile(OUTPUT / 'demo/SoulComposer_Phase1_Demo.zip') as reference:
        original_name = next(name for name in reference.namelist() if Path(name).name == RELEASE_FILES[1])
        original_hash = hashlib.sha256(reference.read(original_name)).hexdigest()
    with httpx.Client(base_url=args.api_url, timeout=180, trust_env=False) as client:
        assert hashlib.sha256(client.get(native).raise_for_status().content).hexdigest() == original_hash
        desktop_route = args.web_url.rstrip('/') + '/studio/' + pid
        lan_route = args.lan_url.rstrip('/') + '/studio/' + pid
        if args.resume_lan:
            capture, offline, desktop = (json.loads((OUTPUT / f'{name}.json').read_text())
                                         for name in ('capture', 'offline', 'desktop'))
            current = client.get('/api/v1/projects/' + pid).raise_for_status().json()
            assert capture['project'] == desktop['project'] == pid
            assert current['bundle_download_url'] == desktop['zipUrl']
            assert current['human_master_url'] == desktop['full']['master_url'] and current['lyric_timing_confirmed']
            print('capture, offline and desktop: previously PASS for ' + pid, flush=True)
        else:
            capture = browser_case('capture', desktop_route, 'playwright-phase4-capture.js')
            offline = browser_case('offline', 'about:blank', 'playwright-phase4-capture.js')
            desktop = browser_case('desktop', desktop_route, 'playwright-phase4-release.js')
        phone = browser_case('lan', lan_route + '?phase4-lan=1', 'playwright-phase4-release.js')
        chorus = capture['chorus']
        master = client.get(chorus['master_url']).raise_for_status().content
        saved_card = (OUTPUT / 'share.html').read_bytes()
        share_url = client.get('/api/v1/projects/' + pid).raise_for_status().json()['share_card_url']
        assert saved_card.startswith(b'<!doctype html>')
        assert saved_card == client.get(share_url).raise_for_status().content
        embedded = re.search(rb'src="data:audio/wav;base64,([\w+/=]+)"', saved_card)
        assert embedded and base64.b64decode(embedded[1], validate=True) == master
        stem = client.get(chorus['processed_vocal_url']).raise_for_status().content
        assert stem != master
        assert hashlib.sha256(client.get(native).raise_for_status().content).hexdigest() == original_hash
        verification = {'chorus': check_wav(master, 30, master=True),
                        'chorus_vocal': check_wav(stem, 30),
                        'initial_zip': check_zip(desktop, client), 'revised_zip': check_zip(phone, client)}
        assert verification['initial_zip']['master']['sha256'] != verification['revised_zip']['master']['sha256']
        assert [verification[k]['timings_ms'][0] for k in ['initial_zip', 'revised_zip']] == [123, 321]
    evidence = {'project_url': lan_route, 'original_instrumental_sha256': original_hash, 'capture': capture, 'offline_card': offline,
                'desktop': desktop, 'lan': phone, 'verification': verification}
    (OUTPUT / 'evidence.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print('Phase 4 browser and artifact checks passed · ' + lan_route)


if __name__ == '__main__':
    main()
