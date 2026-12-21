"""Optional HTTPS for the same local demo. Does not install certificates or change trust."""
import argparse
import asyncio
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NETWORKS = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))


def lan_address(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in network for network in NETWORKS):
        raise ValueError('请指定这台电脑的局域网 IPv4 地址')
    return address


def trusted_identity(address, folder):
    """Use only the local Lancert registration for the current Wi-Fi IP."""
    registration = folder / 'registrations' / (str(address).replace('.', '_') + '.json')
    data = json.loads(registration.read_text())
    host = data['credentials']['hostname']
    if data['target_ip'] != str(address) or not re.fullmatch(r'[a-z0-9-]+\.lancert\.dev', host):
        raise ValueError('局域网域名和当前 IP 不匹配。')
    directory = folder / 'certs' / host
    cert, key = directory / 'fullchain.pem', directory / 'privkey.pem'
    if not key.is_file() or subprocess.run(
        ['openssl','x509','-in',cert,'-checkend','600','-noout'], capture_output=True
    ).returncode:
        raise ValueError('手机预览证书无效或即将过期，请续签。')
    return host, cert, key


async def upgrade_http(reader, writer, host):
    """Old QR codes open the same homepage. Do not proxy plaintext uploads."""
    try:
        headers = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), timeout=5)
        line = headers.split(b'\r\n', 1)[0]
        if line.startswith((b'GET ', b'HEAD ')):
            path = line.split(b' ')[1]
            if not path.startswith(b'/') or not re.fullmatch(rb'[!-~]+', path) or path.startswith(b'/?v=voice'):
                path = b'/'
            response = b'HTTP/1.1 307 Temporary Redirect\r\nLocation: https://' + host.encode('ascii') + b':3443' + path
        else:
            response = b'HTTP/1.1 405 Method Not Allowed'
        writer.write(response + b'\r\nCache-Control: no-store\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
        await writer.drain()
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        writer.close()


def identity(address, folder):
    """A single private IP and a seven-day leaf. Discard the issuer key immediately."""
    directory = folder / str(address)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ca, cert, key = (directory / name for name in ('SoulComposer.cer', 'server.pem', 'server.key'))
    if all(p.is_file() for p in (ca, cert, key)):
        if subprocess.run(['openssl','x509','-in',cert,'-checkend','600','-noout'],
                          stdout=subprocess.DEVNULL).returncode == 0:
            return ca, cert, key
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        def openssl(*args):
            subprocess.run(['openssl', *args], cwd=tmp, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        staging = Path(tmp)
        (staging / 'extensions.cnf').write_text(f"""[req]
prompt=no
distinguished_name=subject
[subject]
CN=SoulComposer WiFi {address}
[issuer]
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
nameConstraints=critical,permitted;IP:{address}/255.255.255.255,permitted;DNS:soulcomposer.invalid
subjectKeyIdentifier=hash
[server]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:{address}
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
""")
        openssl('req','-new','-x509','-newkey','rsa:2048','-nodes','-sha256','-days','8',
                '-config','extensions.cnf','-extensions','issuer','-keyout','issuer.key','-out','issuer.pem')
        # The IP lives only in the SAN. Some TLS stacks validate an IP-shaped CN as DNS.
        openssl('req','-new','-newkey','rsa:2048','-nodes','-sha256','-subj','/O=SoulComposer',
                '-keyout',key.name,'-out','request.csr')
        openssl('x509','-req','-in','request.csr','-CA','issuer.pem','-CAkey','issuer.key',
                '-set_serial',str(secrets.randbits(60)+1),'-days','7','-sha256',
                '-extfile','extensions.cnf','-extensions','server','-out',cert.name)
        (staging/'issuer.key').unlink()
        openssl('verify','-purpose','sslserver','-CAfile','issuer.pem',cert.name)
        openssl('x509','-in','issuer.pem','-outform','DER','-out',ca.name)
        (staging/key.name).chmod(0o600)
        for target in (ca, key, cert):
            (staging/target.name).replace(target)
    return ca, cert, key


def check_demo(melody=False):
    conn = http.client.HTTPConnection('127.0.0.1',13120 if melody else 3001,timeout=5)
    try:
        conn.request('GET','/api/v1/health')
        response = conn.getresponse()
        health = json.load(response) if response.status == 200 else {}
        if health.get('mock_mode') is not True:
            raise SystemExit('仅转发本机演示服务。')
        if melody and health.get("capabilities", {}).get("melody_review_only") is not True:
            raise SystemExit("验收链接仅支持独立旋律分析。")
    finally:
        conn.close()


async def pipe(source, target):
    while data := await asyncio.wait_for(source.read(65536), timeout=180):
        target.write(data)
        await target.drain()


async def connect(reader, writer, port=3001):
    upstream = None
    tasks = []
    try:
        response, upstream = await asyncio.open_connection('127.0.0.1',port)
        tasks = [asyncio.create_task(pipe(reader, upstream)), asyncio.create_task(pipe(response, writer))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except OSError:
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        if upstream:
            upstream.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address', type=lan_address)
    parser.add_argument('--trusted', action='store_true', help='Use an existing Lancert certificate')
    parser.add_argument('--melody', action='store_true', help='Serve the isolated melody review only')
    parser.add_argument('--hostname-only', action='store_true', help='Print the registered name and exit')
    parser.add_argument('--upgrade-http', action='store_true', help='Upgrade previous Wi-Fi links to HTTPS')
    args = parser.parse_args()
    address = args.address
    if args.trusted or args.hostname_only:
        host, cert, key = trusted_identity(address, ROOT/'.data/lancert')
        if args.hostname_only:
            print(host)
            return
    elif args.upgrade_http:
        parser.error('--upgrade-http requires --trusted')
    else:
        ca, cert, key = identity(address, ROOT/'.data/mobile-tls')
    if args.melody and (not args.trusted or args.upgrade_http):
        parser.error('--melody requires --trusted and a separate HTTPS listener')
    check_demo(args.melody)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert,key)
    port = 3444 if args.melody else 3443
    async def forward(reader, writer):
        await connect(reader, writer, 13120 if args.melody else 3001)
    server = await asyncio.start_server(forward, str(address), port, ssl=context)
    async with server:
        if args.trusted:
            print(f'手机主页与直接录音 https://{host}:{port}/',flush=True)
            if args.upgrade_http:
                redirect = await asyncio.start_server(lambda r,w: upgrade_http(r,w,host), str(address), 3001)
                async with redirect:
                    await server.serve_forever()
            else:
                await server.serve_forever()
            return
        public = ROOT / 'output/mobile' / f'SoulComposer-{address}.cer'
        public.parent.mkdir(parents=True, exist_ok=True)
        public.write_bytes(ca.read_bytes())
        print(f'本地录音预览 https://{address}:3443/\n公开证书 {public}\nSHA-256 {hashlib.sha256(public.read_bytes()).hexdigest()}',flush=True)
        await server.serve_forever()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError) as err:
        raise SystemExit(f'无法启动手机 HTTPS 预览：{err}') from None
    except subprocess.CalledProcessError as err:
        raise SystemExit(err.stderr.decode(errors='replace')[:500]) from None
