"""Render an existing studio chorus through Lyria 4 without a new recording or lyric request."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import getpass
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings
from app.schemas.blueprint import PersonaBlueprint
from app.services.cloud_arrangement import arrange_request, render_arranged
from app.services.gemini_client import GeminiClient
from app.services.instrumental_hook import play_score
from app.services.locked_score import locked_score
from app.services.preview_audio import save_preview
from app.services.providers import ProviderUnavailable


def load_source(db_path: Path, pid: str):
    if not re.fullmatch(r'proj_[0-9a-f]{32}', pid):
        raise ValueError('无效的工作台项目编号。')
    with sqlite3.connect(db_path.resolve().as_uri()+'?mode=ro', uri=True) as db:
        row = db.execute('select body from projects where id=?', (pid,)).fetchone()
    if not row:
        raise ValueError('未找到这首歌的本机草稿。')
    project = json.loads(row[0])
    bp = PersonaBlueprint.model_validate(project['blueprint'])
    if bp.project_id != pid or project['project_id'] != pid:
        raise ValueError('项目和蓝图编号不一致。')
    # No recording, references to other tracks, or private notes in the client context.
    source = project['inspiration'].get('humming_metadata') or {}
    metadata = {k:source[k] for k in ('duration_sec', 'pitch_contour_hz') if k in source}
    return bp, {'project_id':pid, 'inspiration':{'humming_metadata':metadata or None}}


def render_pair(client, bp, folder):
    score = locked_score(bp, client.project)
    lyrics = {line.line_id:line.text for section in bp.lyrics_structured for line in section.lines}
    lrc = ''.join(f'[00:{cue["start_sec"]:06.3f}]{lyrics[cue["line_id"]]}\n' for cue in score.cues)
    (folder/'副歌.lrc').write_text(lrc, encoding='utf-8')
    errors = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = {pool.submit(render_arranged,client,folder,bp,v):v[-1].upper() for v in ('ver_a','ver_b')}
        for task in as_completed(tasks):
            side = tasks[task]
            try:
                path = task.result()
                save_preview(path)
                print(f'{side} 版已写入 {path.name}', flush=True)
            except ProviderUnavailable as exc:
                errors.append(f'{side} 版 {exc}')
    if errors:
        raise ProviderUnavailable('\n'.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_id')
    parser.add_argument('--check', action='store_true', help='离线检查两版器乐参考，不访问云端')
    args = parser.parse_args()
    source = Settings()
    bp, preview = load_source(source.database_path, args.project_id)
    score = locked_score(bp, preview)
    print(f'《{bp.song_title_candidates[0]}》 · {score.bpm:g} BPM · {len(score.cues)} 句 · {len(score.notes)} 个音符')
    if args.check:
        for v in ('ver_a','ver_b'):
            _, lead = play_score(v,bp,locked=score)
            payload = arrange_request(bp,v,lead,score)
            print(v, payload['model'], payload['input'][1]['mime_type'], '纯器乐参考已就绪')
        return
    print('本次仅把乐器演奏的旋律和编曲说明发给 Google。哼唱原声和歌词留在本机。')
    print('Lyria 4 两版各 0.10 美元，已成功的相同请求可复用缓存。')
    if input('按回车开始云端编曲，输入其他内容取消 ').strip():
        return
    key = source.gemini_api_key.get_secret_value().strip() or getpass.getpass('输入 Gemini API Key（仅此进程有效） ').strip()
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise SystemExit('未提供有效密钥。')
    settings = Settings(mock_mode=False, data_dir=ROOT/'.data/gemini', gemini_api_key=key)
    base = ROOT/'output/chorus/Lyria-4'
    base.mkdir(parents=True,exist_ok=True)
    folder = Path(mkdtemp(dir=base,prefix='AB-'))
    print(f'保存位置 {folder}',flush=True)
    try:
        render_pair(GeminiClient(settings,preview),bp,folder)
    finally:
        if sys.platform == 'darwin' and any(folder.glob('hook_*.wav')):
            subprocess.run(['open',str(folder)], check=False)


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        raise SystemExit('已停止。') from None
    except ProviderUnavailable as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, ValueError, sqlite3.Error, KeyError):
        raise SystemExit('未能读取本机词曲或保存音频，请检查项目和目录。') from None
