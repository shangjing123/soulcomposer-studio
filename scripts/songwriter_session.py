"""Run only the local melody and songwriting workshop. No provider secret in argv or files."""
from pathlib import Path
import os
import secrets
import signal
import subprocess
import sys
import threading

import uvicorn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.config import Settings
from app.main import create_app
from app.services.gemini_client import GeminiClient
from gemini_setup import check_key

DIALOG = '''
activate
set answer to display dialog "在这台 Mac 上连接 Gemini。仅在你点写词时将文字和旋律特征发送给 Google。密钥只在本次服务运行期间保留。" with title "声律工坊 · 第二步" default answer "" with hidden answer buttons {"暂不连接", "连接 Gemini"} default button "连接 Gemini" cancel button "暂不连接"
return text returned of answer
'''


def unlock(app):
    if not app.state.prompt.acquire(blocking=False):
        return
    try:
        print('等待本机隐藏输入',flush=True)
        response=subprocess.run(['/usr/bin/osascript','-e',DIALOG],capture_output=True)
        if response.returncode:
            print('未完成本机输入，未更改当前连接',flush=True)
            return
        key=response.stdout.decode('utf-8').strip()
        try:
            check_key(key,app.state.settings.gemini_text_model)
        except SystemExit as exc:
            print(str(exc),flush=True)
            return
        # Only the backend text client receives the secret. Mock audio jobs stay isolated.
        app.state.songwriter=GeminiClient(Settings(_env_file=None,gemini_api_key=key,
            gemini_text_model=app.state.settings.gemini_text_model,mock_mode=False),None)
        print('Gemini 写词已连接',flush=True)
    except (OSError,ValueError):
        print('无法打开本机输入窗口，请重新连接',flush=True)
    finally:
        app.state.prompt.release()


def main():
    settings=Settings(mock_mode=True,melody_review_only=True,songwriting_enabled=True,
                      gemini_api_key="",task_backend="local")
    app=create_app(settings)
    app.state.writer_pass=secrets.token_urlsafe(24)
    app.state.prompt=threading.Lock()
    # The private link authorizes text requests on this LAN only and expires with this process.
    ticket=settings.data_dir/'session-link'
    ticket.unlink(missing_ok=True)
    with os.fdopen(os.open(ticket,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
        f.write('#write='+app.state.writer_pass)
    def prompt(*_):
        threading.Thread(target=unlock,args=(app,),daemon=True).start()
    signal.signal(signal.SIGUSR1,prompt)
    if '--gemini' in sys.argv:
        prompt()
    try:
        uvicorn.run(app,host='127.0.0.1',port=18120,access_log=False)
    finally:
        ticket.unlink(missing_ok=True)


if __name__=='__main__':
    main()
