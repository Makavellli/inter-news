"""模板装饰素材解析、预览与上传, 不改变正文或新闻图片。"""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path

from club_news.wechat.client import WechatClient

_ASSET_ATTR_RE = re.compile(r"\b(src|style)\s*=\s*(['\"])(.*?)\2", re.I | re.S)
_ASSET_URL_RE = re.compile(r"\burl\(\s*(['\"]?)(wechat-asset:[^'\"\s)]+)\1\s*\)", re.I)


@dataclass(frozen=True)
class TemplateAsset:
    reference: str
    path: Path
    content: bytes
    content_type: str

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


def load_template_assets(html_text: str, template_path: Path) -> list[TemplateAsset]:
    """只解析模板同目录内的 PNG/JPEG 装饰, 阻止路径越界。"""
    root = template_path.resolve().parent
    assets: list[TemplateAsset] = []
    references = {
        reference
        for match in _ASSET_ATTR_RE.finditer(html_text)
        for reference in _attribute_references(match)
    }
    for reference in sorted(references):
        relative = reference.removeprefix("wechat-asset:")
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            raise ValueError(f"模板装饰素材路径无效: {relative}")
        content = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "image/png"
        assets.append(TemplateAsset(reference, path, content, content_type))
    return assets


def embed_preview_assets(html_text: str, assets: list[TemplateAsset]) -> str:
    """本地预览嵌入素材, 不访问网络。"""
    for asset in assets:
        data = base64.b64encode(asset.content).decode("ascii")
        html_text = _replace_asset_source(
            html_text, asset.reference, f"data:{asset.content_type};base64,{data}"
        )
    return html_text


def upload_template_assets(
    html_text: str, assets: list[TemplateAsset], client: WechatClient
) -> str:
    """每种装饰只上传一次; 失败直接停止, 避免悄悄丢失版式。"""
    for asset in assets:
        url = client.upload_inline_image(asset.content, asset.path.name, asset.content_type)
        html_text = _replace_asset_source(html_text, asset.reference, url)
    return html_text


def _replace_asset_source(html_text: str, reference: str, url: str) -> str:
    def replace_attribute(match: re.Match[str]) -> str:
        value = match.group(3)
        if match.group(1).lower() == "src":
            replaced = url if value == reference else value
        else:
            replaced = _ASSET_URL_RE.sub(
                lambda item: (
                    item.group(0).replace(reference, url)
                    if item.group(2) == reference
                    else item.group(0)
                ),
                value,
            )
        return match.group(0).replace(value, replaced, 1) if replaced != value else match.group(0)

    return _ASSET_ATTR_RE.sub(replace_attribute, html_text)


def _attribute_references(match: re.Match[str]) -> list[str]:
    value = match.group(3)
    if match.group(1).lower() == "src":
        return [value] if value.startswith("wechat-asset:") else []
    return [item.group(2) for item in _ASSET_URL_RE.finditer(value)]
