"""Check saved Playwright CLI results after running the acceptance scripts."""
import json
from pathlib import Path
out = Path(__file__).resolve().parents[1] / 'output' / 'playwright'
for name in ['core-final', 'recovery-acceptance', 'review-regressions-green', 'microphone-final', 'lifecycle-final']:
    data = (out / f'{name}.log').read_text()
    assert '### Ran Playwright code' in data and '### Error' not in data, f'{name}: missing or failing acceptance result'
def read_result(name):
    text = (out / name).read_text()
    return json.JSONDecoder().raw_decode(text[text.index('{'):])[0]
result = read_result('core-final-evidence.log')
assert all(audio['duration'] == 180 and audio['error'] is None for audio in result['audio'])
assert '版本 B' in result['status'] and result['coverWidth'] == 3000
recording = read_result('recording-evidence.log')
assert recording['duration'] == 15 and recording['allTracksEnded']
assert 'Errors: 0, Warnings: 0' in (out / 'core-console.log').read_text()
print('5 browser acceptance scripts passed; B=180s, cover=3000px, recording=15s, no core console errors.')
