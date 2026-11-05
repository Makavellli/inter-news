"""微信公众号 API 客户端: access_token 缓存、图文物料上传与草稿增删查。"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from club_news.config.models import WechatConfig


class _CredentialQueryFilter(logging.Filter):
    """HTTP 库日志中的微信凭据查询参数必须脱敏。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = re.sub(
            r"(?i)((?:access_token|secret|appid)=)[^&\s\"']+", r"\1[REDACTED]", record.getMessage()
        )
        record.args = ()
        return True


logging.getLogger("httpx").addFilter(_CredentialQueryFilter())
logging.getLogger("httpcore").addFilter(_CredentialQueryFilter())


class WechatApiError(RuntimeError):
    """微信公众号 API 返回的业务错误。"""

    def __init__(
        self,
        message: str,
        *,
        errcode: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.errcode = errcode
        self.payload = payload or {}


@dataclass(frozen=True)
class UploadedImage:
    url: str
    media_id: str | None = None


class WechatClient:
    """最小可替换的微信公众号客户端; 密钥从环境变量读取, 不在对象中落盘。"""

    def __init__(
        self,
        config: WechatConfig,
        *,
        app_id: str | None = None,
        app_secret: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._app_id = app_id or os.environ.get(config.app_id_env)
        self._app_secret = app_secret or os.environ.get(config.app_secret_env)
        self._http = httpx.Client(
            base_url=config.api_base_url.rstrip("/"),
            timeout=config.request_timeout_seconds,
            transport=transport,
        )
        self._token: tuple[str, float] | None = None

    @property
    def account_fingerprint(self) -> str:
        """绑定发布记录到账号, 不存储 AppID 或密钥。"""
        return hashlib.sha256((self._app_id or "").encode()).hexdigest()

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> WechatClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def configured(self) -> bool:
        return bool(self._app_id and self._app_secret)

    def _require_credentials(self) -> tuple[str, str]:
        if not self._app_id or not self._app_secret:
            raise RuntimeError(
                f"缺少公众号密钥环境变量: {self._config.app_id_env}, {self._config.app_secret_env}"
            )
        return self._app_id, self._app_secret

    def access_token(self, *, force: bool = False) -> str:
        """获取并缓存 access_token, 提前 120 秒失效。"""
        if not force and self._token is not None:
            token, expires_at = self._token
            if time.monotonic() < expires_at:
                return token
        app_id, app_secret = self._require_credentials()
        payload = self._request(
            "GET",
            "/cgi-bin/token",
            params={
                "grant_type": "client_credential",
                "appid": app_id,
                "secret": app_secret,
            },
        )
        token = str(payload.get("access_token") or "")
        expires_in = int(payload.get("expires_in") or 0)
        if not token or expires_in <= 0:
            raise WechatApiError(f"access_token 响应无效: {payload}", payload=payload)
        self._token = (token, time.monotonic() + max(expires_in - 120, 60))
        return token

    def upload_inline_image(
        self,
        content: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> str:
        """上传图文正文内图片, 返回可直接放入 <img src> 的 URL。"""
        token = self.access_token()
        payload = self._request(
            "POST",
            "/cgi-bin/media/uploadimg",
            params={"access_token": token},
            files={"media": (filename, content, content_type or "image/jpeg")},
        )
        url = str(payload.get("url") or "")
        if not url:
            raise WechatApiError("上传图文图片失败: 未返回 url", payload=payload)
        return url

    def upload_thumb_image(
        self,
        content: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> UploadedImage:
        """上传永久图片素材作为封面, 返回 media_id(和可选 URL)。"""
        token = self.access_token()
        payload = self._request(
            "POST",
            "/cgi-bin/material/add_material",
            params={"access_token": token, "type": "image"},
            files={"media": (filename, content, content_type or "image/jpeg")},
        )
        media_id = str(payload.get("media_id") or "")
        if not media_id:
            raise WechatApiError("上传封面素材失败: 未返回 media_id", payload=payload)
        return UploadedImage(url=str(payload.get("url") or ""), media_id=media_id)

    def add_draft(self, article: dict[str, Any]) -> str:
        """新增草稿, 返回该草稿的 media_id。"""
        token = self.access_token()
        payload = self._request(
            "POST",
            "/cgi-bin/draft/add",
            params={"access_token": token},
            json={"articles": [article]},
        )
        media_id = str(payload.get("media_id") or "")
        if not media_id:
            raise WechatApiError("新增草稿失败: 未返回 media_id", payload=payload)
        return media_id

    def list_drafts(
        self,
        *,
        offset: int = 0,
        count: int = 20,
        no_content: int = 1,
    ) -> dict[str, Any]:
        token = self.access_token()
        return self._request(
            "POST",
            "/cgi-bin/draft/batchget",
            params={"access_token": token},
            json={"offset": offset, "count": count, "no_content": no_content},
        )

    def get_draft(self, media_id: str) -> dict[str, Any]:
        token = self.access_token()
        return self._request(
            "POST",
            "/cgi-bin/draft/get",
            params={"access_token": token},
            json={"media_id": media_id},
        )

    def delete_draft(self, media_id: str) -> dict[str, Any]:
        token = self.access_token()
        return self._request(
            "POST",
            "/cgi-bin/draft/delete",
            params={"access_token": token},
            json={"media_id": media_id},
        )

    def submit_freepublish(self, media_id: str) -> str:
        """把草稿提交正式发布(freepublish/submit), 返回 publish_id(异步任务)。"""
        token = self.access_token()
        payload = self._request(
            "POST",
            "/cgi-bin/freepublish/submit",
            params={"access_token": token},
            json={"media_id": media_id},
        )
        publish_id = str(payload.get("publish_id") or "")
        if not publish_id:
            raise WechatApiError("提交正式发布失败: 未返回 publish_id", payload=payload)
        return publish_id

    def get_freepublish(self, publish_id: str) -> dict[str, Any]:
        """查询正式发布任务状态(freepublish/get)。"""
        token = self.access_token()
        return self._request(
            "POST",
            "/cgi-bin/freepublish/get",
            params={"access_token": token},
            json={"publish_id": publish_id},
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = self._http.request(method, path, params=params, json=json, files=files)
        except httpx.HTTPError as exc:
            # 原始异常可能包含带 AppSecret/access_token 的 URL, 不进入日志或审计。
            raise WechatApiError(f"微信公众号网络请求失败: {type(exc).__name__}") from None
        if response.status_code >= 400:
            raise WechatApiError(
                f"微信公众号 HTTP {response.status_code}: {response.text[:500]}",
                payload={"status_code": response.status_code},
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise WechatApiError(f"微信公众号响应不是 JSON: {response.text[:500]}") from exc
        if not isinstance(payload, dict):
            raise WechatApiError("微信公众号响应不是对象", payload={"response": payload})
        errcode = payload.get("errcode")
        if errcode not in (None, 0):
            raise WechatApiError(
                f"微信公众号 API 错误 errcode={errcode}: {payload.get('errmsg')}",
                errcode=int(errcode),
                payload=payload,
            )
        return payload
