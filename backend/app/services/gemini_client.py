"""The only remote boundary. Google Interactions REST, never expose request bodies or keys."""
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from pydantic import BaseModel, ValidationError

from app.config import Settings
from .providers import ProviderUnavailable

URL = 'https://generativelanguage.googleapis.com/v1beta/interactions'
REVISION = '2026-05-20'
LIMIT = 80 * 1024 * 1024


class GeminiClient:
    def __init__(self, settings: Settings, project: dict | None):
        self.settings = settings
        self.project = project

    def request(self, body: dict, kind: str) -> dict:
        headers = {'x-goog-api-key': self.settings.gemini_api_key.get_secret_value().strip(),
                   'Api-Revision': REVISION}
        try:
            with httpx.Client(timeout=httpx.Timeout(300 if kind == 'audio' else 85, connect=12)) as client:
                with client.stream('POST', URL, headers=headers, json={**body, 'store': False}) as response:
                    if response.status_code != 200:
                        code = response.status_code
                        if code == 429 and body.get("model") == "lyria-4":
                            # Return only a fixed diagnostic. Never reflect the vendor body or key.
                            message = next(response.iter_bytes(chunk_size=8192), b"").lower()
                            if b"limit: 0" in message and (b"free tier" in message or b"free_tier" in message):
                                raise ProviderUnavailable("Lyria 4 免费层编曲额度为 0（429）。请为当前 Google 项目开通付费额度后重试。词稿已保留。")
                        detail = {
                            400: '请检查密钥、地区、模型及输入内容',
                            401: '请检查 API Key',
                            403: '请检查 API Key 权限、地区与计费状态',
                            404: '当前项目无法使用该模型，请核对模型和地区',
                            429: '请求受限，请核对额度与计费状态后再试',
                        }.get(code, '服务暂不可用，请稍后再试')
                        raise ProviderUnavailable(f'Gemini · {body["model"]}（{code}）{detail}')
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        if len(raw) + len(chunk) > LIMIT:
                            raise ProviderUnavailable('Gemini 返回内容过大，未保存')
                        raw.extend(chunk)
            data = json.loads(raw)
            if data.get('status') != 'completed':
                raise ProviderUnavailable('Gemini 未完成生成，请检查输入内容和服务状态')
            parts = [part for step in data['steps'] if step['type'] == 'model_output'
                     for part in step['content'] if part.get('type') == kind]
            if len(parts) != 1:
                raise ProviderUnavailable('Gemini 未返回唯一的可用结果，请检查输入或安全过滤提示')
            return parts[0]
        except (httpx.HTTPError, UnicodeError):
            raise ProviderUnavailable('Gemini 网络错误或等待超时，未自动发起第二次请求') from None
        except (TypeError, AttributeError, ValueError, KeyError):
            raise ProviderUnavailable('Gemini 响应格式无效，未生成作品') from None

    def structured(self, prompt: str | list, schema: type[BaseModel], *, draft_id: str | None = None):
        body = dict(model=self.settings.gemini_text_model, input=prompt,
            response_format={'type':'text', 'mime_type':'application/json',
                             'schema':schema.model_json_schema()})
        # Recheck a paid draft locally after a validation failure. Never serve it as a public asset.
        cache = None
        if draft_id:
            if not re.fullmatch(r"proj_[a-f0-9]{32}",draft_id):
                raise ValueError("无效的创作编号")
            digest = hashlib.sha256(json.dumps([REVISION, body], sort_keys=True).encode()).hexdigest()
            cache = self.settings.data_dir/'gemini-cache'/draft_id/f'draft-{digest}.json'
        try:
            if cache and cache.is_file():
                return schema.model_validate_json(cache.read_bytes())
            part = self.request(body, 'text')
            if cache and isinstance(part.get('text'), str):
                cache.parent.mkdir(parents=True,exist_ok=True)
                with NamedTemporaryFile(dir=cache.parent,delete=False) as out:
                    try:
                        out.write(part['text'].encode())
                        out.close()
                        os.replace(out.name, cache)
                    finally:
                        Path(out.name).unlink(missing_ok=True)
            return schema.model_validate_json(part['text'])
        except (KeyError, TypeError, ValidationError):
            raise ProviderUnavailable('Gemini 返回的创作数据不完整，请调整素材后重试') from None

    def media(self, body: dict, kind: str, decode, *, revision: int | None = None):
        """Cache validated media outside /media. A partial failure needn't repay for a successful step."""
        digest = hashlib.sha256(json.dumps([REVISION, body, revision], sort_keys=True).encode()).hexdigest()
        cache = self.settings.data_dir / 'gemini-cache' / self.project['project_id'] / digest
        if cache.is_file():
            try:
                if cache.stat().st_size > LIMIT:
                    raise ValueError
                return decode(cache.read_bytes())
            except (ValueError, RuntimeError, OSError):
                cache.unlink(missing_ok=True)
                raise ProviderUnavailable('Gemini 本地缓存损坏，已移除，请手动重试') from None
        part = self.request(body, kind)
        try:
            if not part.get('mime_type', '').startswith(kind + '/'):
                raise ValueError
            raw = base64.b64decode(part['data'], validate=True)
            value = decode(raw)
        except ProviderUnavailable:
            raise
        except (ValueError, TypeError, AttributeError, KeyError, RuntimeError, OSError):
            raise ProviderUnavailable('Gemini 返回的媒体无效，请核对素材后重试') from None
        cache.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache.parent, delete=False) as out:
            try:
                out.write(raw)
                out.close()
                os.replace(out.name, cache)
            finally:
                Path(out.name).unlink(missing_ok=True)
        return value
