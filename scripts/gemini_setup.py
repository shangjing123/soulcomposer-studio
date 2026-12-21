"""Prepare offline stems, check a Gemini key or launch an isolated, local-only studio."""
import argparse
import getpass
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import webbrowser

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings
from app.services.providers import ProviderUnavailable


def prepare():
    from app.services.stem_separator import load_model
    try:
        model = load_model()
    except ProviderUnavailable:
        raise SystemExit("分轨模型加载失败。请安装 backend/requirements-gemini.txt 并检查首次下载所需的网络。") from None
    print('本地 Hybrid Demucs 已就绪，包含 ' + ' / '.join(model.sources), flush=True)


def check_key(key, model):
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise SystemExit('请在 backend/.env 设置 GEMINI_API_KEY 或通过启动器隐藏输入。')
    try:
        r = httpx.get('https://generativelanguage.googleapis.com/v1beta/models/'+model,
                      headers={'x-goog-api-key':key}, timeout=20)
    except httpx.HTTPError:
        raise SystemExit('无法连接 Google Gemini 服务。请检查网络和服务可用地区。') from None
    if r.status_code != 200:
        raise SystemExit(f'Gemini 模型查询失败（HTTP {r.status_code}）。请核对密钥、地区、模型和项目权限。')
    print('Gemini 文本模型查询成功。此检查不生成作品，也不验证付费音乐和图片权限。',flush=True)


def wait_for(proc, url):
    until = time.monotonic()+90
    while time.monotonic()<until and proc.poll() is None:
        try:
            if httpx.get(url, timeout=10, trust_env=False).status_code==200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(.5)
    raise SystemExit('工作台未能启动，请查看上方服务日志。')


def start(key):
    node = Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node'
    if not node.is_file():
        node = shutil.which('node')
    if not node or not (ROOT/'frontend/node_modules/next/dist/bin/next').is_file():
        raise SystemExit('请先安装 Node.js 和前端依赖。')
    for port in [8002,3002]:
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1',port))
            except OSError:
                raise SystemExit(f'端口 {port} 已占用，请检查已打开的本机服务。') from None
    api_url = 'http://127.0.0.1:8002'
    web_url = 'http://127.0.0.1:3002'
    public_env = {k:v for k,v in os.environ.items() if k not in ('GEMINI_API_KEY','GOOGLE_API_KEY','KILO_API_KEY')}
    public_env.update(API_INTERNAL_URL=api_url, SOULCOMPOSER_GEMINI_DEV='1', NEXT_TELEMETRY_DISABLED='1')
    private_env = dict(public_env, GEMINI_API_KEY=key, MOCK_MODE='false', TASK_BACKEND='local',
                       DATA_DIR=str(ROOT/'.data/gemini'))
    processes = []
    try:
        subprocess.run([node,'scripts/prepare-audio.cjs'],cwd=ROOT/'frontend',env=public_env,check=True)
        api = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--app-dir','backend',
                                '--host','127.0.0.1','--port','8002'],cwd=ROOT,env=private_env)
        processes.append(api)
        wait_for(api,api_url+'/api/v1/health')
        web = subprocess.Popen([node,'node_modules/next/dist/bin/next','dev','--hostname','127.0.0.1',
                                '--port','3002'],cwd=ROOT/'frontend',env=public_env)
        processes.append(web)
        wait_for(web,web_url)
        if httpx.get(web_url+'/api/v1/health',trust_env=False).json().get('creation_mode')!='gemini':
            raise SystemExit('前端未连接到 Gemini 后端。')
        print(f'Gemini 创作已开启，访问 {web_url} 。点击创作会调用计费服务。按 Ctrl+C 关闭。',flush=True)
        webbrowser.open(web_url)
        while all(p.poll() is None for p in processes):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--prepare',action='store_true',help='本地分轨预热，首次下载约 319 MiB')
    actions.add_argument('--check',action='store_true',help='只查询文本模型，不生成付费内容')
    actions.add_argument('--start',action='store_true',help='本机 Gemini 工作台，独立端口 3002')
    args = parser.parse_args()
    if args.prepare:
        prepare()
    else:
        settings=Settings()
        key=settings.gemini_api_key.get_secret_value().strip()
        if not key and args.start and sys.stdin.isatty():
            key=getpass.getpass('输入 Gemini API Key（隐藏输入，仅本次运行有效） ').strip()
        check_key(key,settings.gemini_text_model)
        if args.start:
            # Free Torch and the 319 MiB weights before starting Next and the API.
            subprocess.run([sys.executable, __file__, '--prepare'], check=True,
                           env={k:v for k,v in os.environ.items() if k not in ('GEMINI_API_KEY','GOOGLE_API_KEY','KILO_API_KEY')})
            start(key)
