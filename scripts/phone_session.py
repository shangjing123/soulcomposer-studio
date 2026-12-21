"""Private phone studio. Only the local API process reads the Kilo credential."""
import asyncio
import os
import secrets
import ssl
import sys
import threading

import uvicorn

from kilo_audition import ROOT,credential
from mobile_https import trusted_identity,lan_address,connect
from app.config import Settings
from app.main import create_app
from app.services.phone_arrangement import SongArranger
from app.services.phone_archive import Archive

def run():
    os.umask(0o077)
    ip=lan_address(sys.argv[1])
    host,cert,key=trusted_identity(ip,ROOT/'.data/lancert')
    folder=ROOT/'.data/phone-studio'
    folder.mkdir(exist_ok=True,mode=0o700)
    path=folder/'pass'
    if not path.exists():
        path.write_text(secrets.token_urlsafe(24))
    secret=path.read_text().strip()
    if len(secret)!=32:
        raise ValueError('Invalid phone ticket')
    service=SongArranger(folder/'tracks',secret,credential)
    settings=Settings(_env_file=None,data_dir=folder,mock_mode=True,task_backend='local',
                      melody_review_only=True,songwriting_enabled=True,gemini_api_key='')
    app=create_app(settings,arranger=service)
    local=folder/'finish-pass'
    if not local.exists():
        local.write_text(secrets.token_urlsafe(24))
    app.state.finish.ticket=local.read_text().strip()
    if len(app.state.finish.ticket)!=32 or app.state.finish.ticket==secret:
        raise ValueError('Invalid recording link')
    app.state.finish.archive=Archive(folder,app.state.finish)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert,key)
    async def main():
        async def accept(reader,writer):
            await connect(reader,writer,13126)
        server=await asyncio.start_server(accept,str(ip),3446,ssl=context)
        async with server:
            config=uvicorn.Config(app,host='127.0.0.1',port=18126,access_log=False)
            print(f'Studio ready on {host}:3446',flush=True)
            await uvicorn.Server(config).serve()
    asyncio.run(main())

if __name__=='__main__':
    run()
