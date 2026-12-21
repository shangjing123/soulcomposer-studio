"""A single-use deployment for invited testers. Does not serve the owner's LAN app."""
import os
import hmac
import re
import secrets
import sys
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from kilo_audition import ROOT, credential
from app.config import Settings
from app.main import create_app
from app.services.phone_arrangement import SongArranger
from app.services.phone_archive import Archive

COOKIE = '__Host-soul-invite'
WEB = ROOT / 'output/mobile/guest-studio'
DATA = ROOT / '.data/guest-studio'


def make_app(host, invite, storage, key_provider=credential):
    if not re.fullmatch(r'[a-z0-9-]+\.trycloudflare\.com', host) or not re.fullmatch(r'[\w-]{32}', invite):
        raise ValueError('Invalid trial configuration')
    origin = 'https://' + host
    # Keep the invitation usable across a restart on this same public host.
    access = hmac.digest(invite.encode(), ('guest:'+host).encode(), 'sha256').hex()
    # "trial" denotes the frontend mode only. Invitation and login are enforced below.
    service = SongArranger(storage / 'tracks', 'trial', key_provider)
    cfg = Settings(_env_file=None, data_dir=storage, mock_mode=True, task_backend='local',
                   melody_review_only=True, songwriting_enabled=True, gemini_api_key='')
    api = create_app(cfg, arranger=service)
    archive = Archive(storage, api.state.finish)
    api.state.finish.archive = archive

    def matches(got, expected):
        return got.isascii() and secrets.compare_digest(got, expected)

    def admitted(request):
        value = request.cookies.get(COOKIE, '')
        if matches(value, access):
            return True
        # Old tabs have a per-process invitation. Only migrate an authenticated
        # session from this host, so a retry doesn't discard an unsaved recording.
        if (re.fullmatch(r'[a-zA-Z0-9_-]{48}', value)
                and archive.session(request, required=False)):
            request.state.renew_invitation = True
            return True
        return False

    async def enter(request):
        if not matches(request.path_params['invite'], invite):
            return PlainTextResponse('邀请已失效，请使用最新二维码。', status_code=404)
        response = RedirectResponse('/try', status_code=303)
        response.set_cookie(COOKIE, access, path='/', secure=True, httponly=True, samesite='lax')
        return response

    async def home(request):
        if not admitted(request):
            return PlainTextResponse('请扫描声律工坊的邀请二维码进入。', status_code=403)
        return FileResponse(WEB / '.next/server/app/try.html', media_type='text/html')

    async def icon(request):
        return FileResponse(WEB / 'public/favicon.ico')

    # Only the built page and its static assets are exposed. The separate app's
    # lifespan owns the model pool and local mixing cache.
    public = Starlette(routes=[
        Route('/join/{invite}', enter), Route('/try', home), Route('/', home),
        Route('/favicon.ico', icon),
        Mount('/_next/static', app=StaticFiles(directory=WEB / '.next/static')),
        *[Mount('/' + d, app=StaticFiles(directory=WEB / 'public' / d))
          for d in ('studio', 'worklets', 'audio')],
    ])

    async def gateway(scope, receive, send):
        if scope['type'] == 'lifespan':
            return await api(scope, receive, send)
        request = Request(scope)
        path = scope['path']

        async def headers(message):
            if message['type'] == 'http.response.start':
                if getattr(request.state, 'renew_invitation', False):
                    message['headers'].append((b'set-cookie',
                        f'{COOKIE}={access}; Path=/; Secure; HttpOnly; SameSite=Lax'.encode()))
                message['headers'].extend([
                    (b'x-robots-tag', b'noindex, nofollow'),
                    (b'referrer-policy', b'no-referrer'),
                    (b'permissions-policy', b'camera=(), microphone=(self)'),
                    (b'x-content-type-options', b'nosniff'),
                    (b'content-security-policy', b"frame-ancestors 'none'; base-uri 'self'"),
                ])
                if not path.startswith(('/_next/static/', '/audio/', '/studio/', '/worklets/')):
                    message['headers'].append((b'cache-control', b'private, no-store'))
            await send(message)

        def deny(code, detail):
            return JSONResponse(dict(detail=detail), code)(scope, receive, headers)

        if request.headers.get('host') != host:
            return await deny(403, '请使用邀请链接。')
        if not path.startswith('/api/'):
            return await public(scope, receive, headers)
        if not admitted(request):
            return await deny(403, '请重新扫码进入。')
        if request.method not in {'GET', 'POST'} or not path.startswith('/api/v1/inspiration/'):
            return await deny(404, '请从创作台进入。')
        if request.method == 'POST':
            if request.headers.get('origin') != origin:
                return await deny(403, '请在当前页面操作。')
            length = request.headers.get('content-length', '')
            limit = 64*1024**2 if path.endswith(('/vocal-line', '/decode-audio', '/analyze-humming')) else 1024**2
            if not length.isdigit() or len(length) > 9 or int(length) > limit:
                return await deny(413, '请求过大，请缩短录音后重试。')
        if path != '/api/v1/inspiration/vocal-account' and not archive.session(request, required=False):
            return await deny(401, '请登录后创作。')
        return await api(scope, receive, headers)

    return gateway


if __name__ == '__main__':
    os.umask(0o077)
    credential()  # Check only the local file format. No generation at startup.
    host = sys.argv[1]
    token = (DATA / 'invitation').read_text().strip()
    uvicorn.run(make_app(host, token, DATA), host='127.0.0.1', port=13230, ws='none',
                proxy_headers=False, access_log=False, server_header=False)
