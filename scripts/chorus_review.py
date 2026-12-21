"""Serve only the selected thirty-second take on the existing private Wi-Fi certificate."""
from pathlib import Path
import hashlib
import sys

import uvicorn
from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse
from starlette.routing import Route
from mobile_https import ROOT, lan_address, trusted_identity

TRACK = ROOT/'output/chorus/lyria-kilo/hook_ver_b.m4a'
PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow"><link rel="icon" href="data:,">
<title>山后别相逢 · 副歌试听</title>
<style>
body{margin:0;background:#fbfaf7;display:grid;place-items:center;min-height:100svh;color:#111110}
button{font:550 17px "PingFang SC",system-ui,sans-serif;border:0;padding:0 30px;min-width:176px;min-height:56px;border-radius:40px;background:#111110;color:#fbfaf7;display:flex;align-items:center;justify-content:center;gap:12px;touch-action:manipulation}
button:before{content:"";border:8px solid transparent;border-left:13px solid currentColor;border-right:0}
button[aria-pressed=true]{background:#e6e1ff;color:#111110}
button[aria-pressed=true]:before{border:0;border-inline:4px solid currentColor;width:5px;height:16px}
</style>
<button type="button" aria-pressed="false">试听副歌</button>
<audio preload="metadata" src="./chorus.m4a" playsinline></audio>
<script>
const a=document.querySelector('audio'),button=document.querySelector('button');
function show(text,active=false){button.textContent=text;button.setAttribute('aria-pressed',String(active))}
button.onclick=async()=>{
 if(!a.paused){a.pause();return}
 if(a.error)a.load();
 try{await a.play()}catch(e){if(e.name!=='AbortError')show('重新试听')}
};
a.onplay=()=>show('暂停播放',true);
a.onpause=()=>show(a.ended?'再听一次':'继续试听');
a.onended=()=>show('再听一次');
a.onerror=()=>show('重新试听');
</script></html>"""

def make_app(track):
    version=hashlib.sha256(track.read_bytes()).hexdigest()[:16]
    prefix=f'/listen/{version}/'
    async def index(request):
        return HTMLResponse(PAGE,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
            'Permissions-Policy':'camera=(), microphone=()'})
    async def audio(request):
        return FileResponse(track,media_type='audio/mp4',headers={'Cache-Control':'private, max-age=3600'})
    return Starlette(routes=[Route(prefix,index),Route(prefix+'chorus.m4a',audio)]),prefix

if __name__=='__main__':
    ip=lan_address(sys.argv[1])
    host,cert,key=trusted_identity(ip,ROOT/'.data/lancert')
    app,prefix=make_app(TRACK)
    print(f'https://{host}:3445{prefix}',flush=True)
    uvicorn.run(app,host=str(ip),port=3445,ssl_certfile=str(cert),ssl_keyfile=str(key),access_log=False)
