import base64
import pytest
from app.services.kilo_lyria import arrangement, edit, read_reply, GatewayError

def test_same_guide_and_different_band():
    a,b=[arrangement(b"piano",s) for s in ("A","B")]
    def parts(req): return req["contents"][0]["parts"]
    assert parts(a)[0] == parts(b)[0]
    assert "piano" == base64.b64decode(parts(a)[0]["inlineData"]["data"]).decode()
    assert parts(a)[1] != parts(b)[1]
    assert all('no vocals' in parts(x)[1]['text'].lower() for x in (a,b))

def test_signed_part_is_passed_to_edit():
    part={'inlineData':{'data':'YWJj','mimeType':'audio/mpeg'},'thoughtSignature':'sig'}
    raw={'candidates':[{'content':{'parts':[{'text':'plan'},part]}}]}
    assert read_reply(raw)==(part,b'abc')
    parts=edit(part)['contents'][0]['parts']
    assert parts[0]==part and '0:10' in parts[1]['text'] and '0:18' in parts[1]['text']
    with pytest.raises(GatewayError):
        read_reply({"candidates":[{"content":{"parts":[{"text":"no audio"}]}}]})

def test_music_stream():
    from app.services.kilo_lyria import chat_body, music_stream
    b = chat_body(arrangement(b'piano','A'))
    assert b['stream'] and b['modalities']==['text','audio']
    assert b['messages'][0]['content'][0]['input_audio']['data']=='cGlhbm8='
    assert b['model']=='google/lyria-4'
    s = b'data: {"choices":[{"delta":{"audio":{"data":"YWJj"}}}]}\n\ndata: {"choices":[{"delta":{"audio":{"data":"ZA=="}}}]}\n\ndata: [DONE]\n'
    part,wav=read_reply(music_stream(s))
    assert wav==b'abcd'
    assert chat_body(edit(part))['messages'][0]['content'][0]['input_audio']['format']=='mp3'

def test_patch_preserves_the_surrounding_samples():
    import numpy as np
    from app.services.kilo_lyria import patch_window
    x=np.random.default_rng(100).normal(0,.1,(40000,2))
    y=x.copy()
    y[26000:34000]*=.25
    y=np.pad(.95*y,((47,0),(0,0)))
    out,stats=patch_window(x,y,1000,26,34)
    assert np.array_equal(out[:26000],x[:26000]) and np.array_equal(out[34000:],x[34000:])
    assert np.allclose(out[26500:33500],x[26500:33500]*.25,atol=1e-5)
    assert stats['lag_samples']==47
    with pytest.raises(GatewayError):
        patch_window(x,y[::-1],1000,26,34)
