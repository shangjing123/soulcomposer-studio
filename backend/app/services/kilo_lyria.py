"""Kilo streaming music adapter. Keep this client off the public review server."""
import base64
import binascii
import http.client
import json
import ssl

import certifi

HOST = 'ai-gateway.kilo.ai'
MODEL = "google/lyria-4"
ROUTE = '/api/v1/chat/completions'


class GatewayError(RuntimeError):
    pass


def arrangement(wav: bytes, side: str) -> dict:
    sound = {
        'A': 'Intimate unplugged folk trio in a small wood room. Respond to the piano with '
             'warm alternating-bass steel-string acoustic guitar fingerpicking, woody upright bass '
             'and whisper-quiet real brush snare. Let the brushes wait until the second phrase. '
             'Let open strings ring between breaths, spare voicings, human rubato inside the beat.',
        'B': 'Live indie folk-rock quartet. Clean tube electric guitar with a soft tremolo and '
             'small spring reverb plays broken voicings, warm fingered electric bass, close dry '
             'real acoustic drums with a clear snare backbeat and kick from the start. '
             'Gather momentum on the refrain, expressive fills at phrase ends, no distortion.',
    }[side]
    text = (
        'Overdub the band across this ENTIRE recording. Start the accompaniment immediately at 0:00 '
        'with the very first piano note. No intro. Keep this piano melody on its exact timeline '
        'and build a full live band arrangement around it. ' + sound +
        ' An intimate, bittersweet indie folk chorus, F major, tempo 93 BPM, 4/4. '
        'Play under every phrase from the opening beat to the last chord. Natural dynamics, '
        'studio acoustic detail and moving inner voices. Instrumental only. No vocals, no singing, '
        'no humming, no speech. Same length as source. Do not extend.'
    )
    return instrumental_request(wav, text)


def instrumental_request(wav: bytes, text: str) -> dict:
    part = {'inlineData': {'mimeType': 'audio/wav', 'data': base64.b64encode(wav).decode('ascii')}}
    return _body(part, text)


def _body(part: dict, text: str) -> dict:
    return {'contents': [{'role': 'user', 'parts': [part, {'text': text}]}]}


def edit(part: dict, start: int=10) -> dict:
    if not 0 <= start <= 51:
        raise ValueError('invalid eight-second edit window')
    t1, t2 = f"0:{start:02d}", f"0:{start+8:02d}"
    return _body(part, f'Edit only from {t1} to {t2} of this exact track. Drop out all the drums and '
                 'percussion for those eight seconds so the piano melody and guitar have space. '
                 'Keep the exact piano melody, harmony, tempo and length. Bring the original full '
                 f'drum groove back at {t2}. Keep everything before {t1} and after {t2} identical '
                 'to the supplied audio. Instrumental only. No vocals or humming.')


def read_reply(reply: dict) -> tuple[dict, bytes]:
    try:
        parts = reply['candidates'][0]['content']['parts']
        part = next(p for p in parts if p.get('inlineData',{}).get('mimeType','').startswith('audio/'))
        data = base64.b64decode(part['inlineData']['data'],validate=True)
        if not data:
            raise ValueError()
        return part, data
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration, ValueError, binascii.Error):
        raise GatewayError('No decodable audio in gateway response') from None


def request(body: dict, token: str) -> tuple[int, dict]:
    # A single paid request, no redirects or retry on ambiguous timeouts.
    return post_chat(chat_body(body),token)


def post_chat(body: dict,token: str) -> tuple[int,dict]:
    payload = json.dumps(body,separators=(',',':')).encode()
    if len(payload)>20*1024*1024:
        raise GatewayError('Request exceeds gateway limit')
    structured = (body.get('response_format') or {}).get('type') == 'json_schema'
    timeout = 300 if body.get('stream') else (85 if structured else 70)
    conn = http.client.HTTPSConnection(HOST, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where()))
    try:
        conn.request('POST', ROUTE, payload, {
            'Content-Type':'application/json','Authorization':'Bearer '+token,'Accept':'text/event-stream' if body.get('stream') else 'application/json'})
        response = conn.getresponse()
        raw = response.read(96 * 1024 * 1024)
        try:
            if status_is_stream(response,raw):
                reply = _text_stream(raw) if structured else music_stream(raw)
            else:
                reply = json.loads(raw)
        except ValueError:
            reply = {"error":"non JSON or corrupt stream"}
        return response.status, reply
    finally:
        conn.close()


def chat_body(body: dict) -> dict:
    # Kilo rejects the native generateContent route. This endpoint re-uploads
    # the instrumental for edits and cannot forward a Gemini thought signature.
    ref, prompt = body['contents'][0]['parts']
    track = ref['inlineData']
    fmt = {'audio/wav':'wav','audio/mpeg':'mp3','audio/mp3':'mp3'}[track['mimeType']]
    content = [{'type':'input_audio','input_audio':{'data':track['data'],'format':fmt}},
               {'type':'text','text':prompt['text']}]
    return {'model':MODEL,'messages':[{'role':'user','content':content}],
            'modalities':['text','audio'],'stream':True}


def status_is_stream(response,raw):
    return 'event-stream' in response.getheader('Content-Type','') or raw.lstrip().startswith((b'data:',b':'))


def _text_stream(raw: bytes) -> dict:
    # Some routes send SSE even for non-streaming requests. Keep visible text only.
    chunks, usage, finish = [], {}, None
    for line in raw.splitlines():
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        event = json.loads(data)
        if event.get("error"):
            return {"error": "stream interrupted"}
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices") or []:
            if choice.get("index", 0) != 0:
                continue
            message = choice.get("delta") or choice.get("message") or {}
            part = message.get("content")
            if isinstance(part, str):
                chunks.append(part)
            finish = choice.get("finish_reason") or finish
    return {"choices": [{"message": {"content": "".join(chunks)}, "finish_reason": finish}], "usage": usage}


def music_stream(raw: bytes) -> dict:
    chunks = []
    meta = {}
    for line in raw.splitlines():
        if not line.startswith(b'data:'):
            continue
        line=line[5:].strip()
        if line==b'[DONE]' or not line:
            continue
        event=json.loads(line)
        if 'error' in event:
            return {'error':event['error']}
        if event.get('usage'):
            meta['usage']=event['usage']
        for choice in event.get('choices',[]):
            if choice.get('index',0)!=0: continue
            delta=choice.get('delta') or choice.get('message') or {}
            data=(delta.get('audio') or {}).get('data')
            if data: chunks.append(data)
            if choice.get('finish_reason'): meta['finish']=choice['finish_reason']
            meta['fields']=list(set(meta.get('fields',[])).union(delta.keys()))
    if not chunks: return meta
    if any('=' in c for c in chunks[:-1]):
        b64=base64.b64encode(b''.join(base64.b64decode(c,validate=True) for c in chunks)).decode()
    else:
        b64=''.join(chunks)
    mime='audio/wav' if b64.startswith('UklG') else 'audio/mpeg'
    meta['candidates']=[{'content':{'parts':[{'inlineData':{'data':b64,'mimeType':mime}}]}}]
    return meta


def patch_window(dry, wet, rate, start, end):
    """Match MP3 padding and gain. Discard any model changes outside the requested span."""
    import numpy as np
    from scipy.signal import correlate

    lo,hi=round(start*rate),round(end*rate)
    if not rate <= lo < hi <= len(dry)-rate or hi-lo < .25*rate:
        raise GatewayError("Missing alignment handles")
    ref = dry.mean(axis=1)
    new = wet.mean(axis=1)
    n = min(lo,6*rate)
    lag = int(correlate(new[:n+rate],ref[:n],mode='valid').argmax())
    if lag > rate//3 or len(new)-lag < hi+rate:
        raise GatewayError('Invalid time offset')
    z = new[lag:lag+len(ref)]
    x = ref[:len(z)]
    pre = slice(0,lo-rate//2)
    post = slice(hi+rate//2,None)
    def corr(s):
        return float(np.corrcoef(x[s],z[s])[0,1])
    report = dict(lag_samples=lag, before=corr(pre), inside=corr(slice(lo,hi)), after=corr(post))
    if not(.85 < report['before'] and .85 < report['after']):
        raise GatewayError('Outside of requested edit no longer matches source')
    wet_gain = np.linalg.norm(z[pre])/np.linalg.norm(x[pre])
    if not .5 < wet_gain < 2:
        raise GatewayError('Outside of edit gain mismatch')
    w = np.ones(hi-lo)
    fade = round(.065*rate)
    w[:fade] = np.sin(np.linspace(0,np.pi/2,fade))**2
    w[-fade:] = w[:fade][::-1]
    out = dry.copy()
    out[lo:hi] += w[:,None]*(wet[lo+lag:hi+lag]/wet_gain-dry[lo:hi])
    return out,report
