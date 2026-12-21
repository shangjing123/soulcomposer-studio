"""Check the LAN TLS preview without changing this machine's trust settings."""
import asyncio
import ipaddress
import json
from pathlib import Path
import ssl
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
try:
    import mobile_https
finally:
    sys.path.pop(0)


class PreviewTests(unittest.TestCase):
    def test_trusted_preview_requires_matching_lan_registration(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            address = mobile_https.lan_address('192.168.10.42')
            host = 'test-name.lancert.dev'
            certs = folder/'certs'/host
            certs.mkdir(parents=True)
            _, cert, key = mobile_https.identity(address,folder)
            cert.rename(certs/'fullchain.pem')
            key.rename(certs/'privkey.pem')
            registration = folder/'registrations'/'192_168_10_42.json'
            registration.parent.mkdir()
            for ip, name in [('192.168.10.41',host),(str(address),'../test.lancert.dev'),(str(address),host)]:
                registration.write_text(json.dumps({'target_ip':ip, 'credentials':{'hostname':name}}))
                if ip == str(address) and name == host:
                    self.assertEqual(mobile_https.trusted_identity(address, folder)[0], host)
                else:
                    with self.assertRaises(ValueError):
                        mobile_https.trusted_identity(address, folder)

    def test_private_addresses_only(self):
        for host in ('0.0.0.0', '127.0.0.1', '1.1.1.1', 'example.com'):
            with self.assertRaises(ValueError):
                mobile_https.lan_address(host)
        self.assertEqual(mobile_https.lan_address('192.168.10.42'),ipaddress.IPv4Address('192.168.10.42'))

    def test_certificate_scope_and_reuse(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path)
            address = mobile_https.lan_address('192.168.10.42')
            ca, cert, key = mobile_https.identity(address,folder)
            assert ca.read_bytes() and key.stat().st_mode & 0o077 == 0
            first = ca.read_bytes()
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert,key)
            mobile_https.identity(address,folder)
            self.assertEqual(ca.read_bytes(), first)
            self.assertEqual(len([p for p in folder.rglob('*') if p.is_file() and b'PRIVATE KEY' in p.read_bytes()]),1)
            # Use real hostname and chain verification with a private in-memory trust store.
            trust = ssl.create_default_context(cadata=ca.read_bytes())
            incoming, outgoing, peer, replies = (ssl.MemoryBIO() for _ in range(4))
            client = trust.wrap_bio(incoming, outgoing, server_hostname=str(address))
            server = context.wrap_bio(peer, replies, server_side=True)
            for _ in range(10):
                try:
                    client.do_handshake()
                    break
                except ssl.SSLWantReadError:
                    peer.write(outgoing.read())
                try:
                    server.do_handshake()
                except ssl.SSLWantReadError:
                    pass
                incoming.write(replies.read())
            self.assertEqual(client.getpeercert()['subjectAltName'],(('IP Address',str(address)),))


class UpgradeTests(unittest.IsolatedAsyncioTestCase):
    async def test_old_qr_is_upgraded_and_plaintext_uploads_are_not_forwarded(self):
        host = 'test-name.lancert.dev'
        gateway = await asyncio.start_server(lambda r,w: mobile_https.upgrade_http(r,w,host),'127.0.0.1',0)
        async with gateway:
            async def request(line):
                reader,writer = await asyncio.open_connection(*gateway.sockets[0].getsockname())
                writer.write(line+b' HTTP/1.1\r\nHost: other.example\r\n\r\n')
                await writer.drain()
                data=await reader.read()
                writer.close()
                await writer.wait_closed()
                return data
            self.assertIn(b'Location: https://test-name.lancert.dev:3443/\r\n',await request(b'GET /?v=voice'))
            self.assertIn(b'Location: https://test-name.lancert.dev:3443/studio/voice-demo.m4a',await request(b'GET /studio/voice-demo.m4a'))
            self.assertIn(b'405 Method Not Allowed',await request(b'POST /api/v1/inspiration/analyze-humming'))


if __name__ == '__main__':
    unittest.main()
