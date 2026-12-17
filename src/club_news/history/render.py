"""Expand the supplied V2 master. No model-generated markup."""

import base64
import hashlib
import re
from copy import deepcopy
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from pydantic import Field

from .base import Data, Schema, Text, digest, write
from .research import Run


class Asset(Schema):
    target: Text
    url: str = ""
    caption: Text
    licenseStatus: Literal["UNKNOWN", "APPROVED", "REJECTED", "PROOF_ONLY"]
    confirmed: bool = False
    creator: str = ""
    license: str = ""
    source: str = ""
    illustration: bool = False
    internalCredit: bool = False
    media: str = Field(default="", pattern=r"^(?:[a-f0-9]{64}\.(?:jpg|png))?$")
    detail: str = ""
    afterParagraph: int | None = Field(default=None, ge=0)
    maxWidth: int | None = Field(default=None, ge=100, le=1200)


def safe(url: str) -> str:
    u = urlsplit(url)
    if (
        not u.hostname
        or u.scheme != "https"
        or u.username is not None
        or re.search(r'[\s\\<>"\x00-\x1f]', url)
    ):
        raise ValueError("invalid link")
    return url


def image_src(a: Asset, media_root: Path | None) -> str:
    if not a.media:
        return safe(a.url)
    if media_root is None or a.url:
        raise ValueError("specify one image source")
    path = media_root / a.media
    if path.resolve().parent != media_root.resolve() or path.stat().st_size > 8_000_000:
        raise ValueError("invalid media path or size")
    raw = path.read_bytes()
    mime, magic = (
        ("png", b"\x89PNG\r\n\x1a\n") if path.suffix == ".png" else ("jpeg", b"\xff\xd8\xff")
    )
    if not raw.startswith(magic) or hashlib.sha256(raw).hexdigest() != path.stem:
        raise ValueError("invalid media format or digest")
    return f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii")


def picture(parent: ET.Element, a: Asset, index: int, media_root: Path | None) -> None:
    if not a.creator.strip() or not a.license.strip():
        raise ValueError("missing attribution")
    inset = (
        "margin:15px 0 0;padding:6px;" if a.target == "COVER" else "margin:19px 0 24px;padding:7px;"
    )
    frame = ET.SubElement(
        parent,
        "section",
        style=inset + "background:#F8F5EE;border:1px solid #E1D8C7;text-align:center;",
    )
    width = f"{a.maxWidth}px" if a.maxWidth else "100%"
    ET.SubElement(
        frame,
        "img",
        src=image_src(a, media_root),
        alt=a.caption,
        style=f"display:block;width:100%;max-width:{width};height:auto;margin:0 auto;",
    )
    tag = "ILLUSTRATION" if a.illustration else "ARCHIVE"
    ET.SubElement(
        frame,
        "p",
        style="margin:9px 4px 0;font-size:11px;color:#90733B;font-weight:700;letter-spacing:1px;",
    ).text = f"{tag} · {index:02}"
    ET.SubElement(
        frame,
        "p",
        style="margin:4px 4px 0;font-size:13px;line-height:1.6;color:#071D49;font-weight:700;",
    ).text = a.caption
    if a.detail:
        ET.SubElement(
            frame, "p", style="margin:5px 4px 0;font-size:12px;line-height:1.7;color:#596575;"
        ).text = a.detail
    if a.illustration and a.media and not a.source and a.internalCredit:
        return
    credit = ET.SubElement(
        frame, "p", style="margin:5px 4px 2px;font-size:11px;line-height:1.7;color:#687584;"
    )
    if a.source:
        ET.SubElement(
            credit, "a", href=safe(a.source), style="color:#0757B8;text-decoration:none;"
        ).text = a.creator
        credit[0].tail = " · " + a.license
    elif a.illustration and a.media:
        credit.text = a.creator + " · " + a.license
    else:
        raise ValueError("missing source page")


def placements(article: Data) -> dict[tuple[str, int], list[Asset]]:
    sizes = {"COVER": 0, **{ch["chapterId"]: len(ch["paragraphs"]) for ch in article["chapters"]}}
    result: dict[tuple[str, int], list[Asset]] = {}
    for item in article["assets"]:
        a = Asset.model_validate(item)
        proof_asset = (
            a.licenseStatus == "PROOF_ONLY"
            and a.media
            and article.get("proofOnly")
            and article.get("issueNo") is None
        )
        if not a.confirmed or (a.licenseStatus != "APPROVED" and not proof_asset):
            continue
        if a.target not in sizes:
            raise ValueError("unknown image target")
        pos = a.afterParagraph if a.afterParagraph is not None else sizes[a.target]
        if pos > sizes[a.target]:
            raise ValueError("image outside chapter")
        result.setdefault((a.target, pos), []).append(a)
    return result


def render(a: Data, template: Path, media_root: Path | None = None) -> str:
    raw = template.read_text(encoding="utf8")
    root = ET.fromstring(
        raw[raw.index("<section") : raw.index("</body>")].replace("&nbsp;", "&#160;")
    )
    header, _, cover, lead, _, body, _ = root[0]
    root.attrib["style"] += "overflow-wrap:anywhere;word-break:break-word;"
    issue = f"{a['issueNo']:03}" if a["issueNo"] else "DRAFT"
    header[1].text = a["columnName"]
    header[2].text = (header[2].text or "").replace("{期号}", issue)
    card = cover[0][0]
    for pos, key in [
        (1, "historicalYear"),
        (2, "historicalDate"),
        (4, "category"),
        (5, "title"),
        (6, "subtitle"),
    ]:
        card[pos].text = a[key]
    card[7].text = a["archiveTag"] + "　·　STORIES VOL. " + issue
    gallery = placements(a)
    index = 0

    def place(parent: ET.Element, target: str, pos: int) -> None:
        nonlocal index
        for asset in gallery.get((target, pos), []):
            index += 1
            picture(parent, asset, index, media_root)

    place(cover, "COVER", 0)
    lead[1][0].text = a["prologue"]
    heading, para, divider, _, _, timeline, _, _, stats, end, question, refs = body
    del body[:]
    if not a["chapters"] or not a["references"]:
        raise ValueError("incomplete article")
    for i, ch in enumerate(a["chapters"], 1):
        if i > 1:
            body.append(deepcopy(divider))
        h = deepcopy(heading)
        h[0][0].text = f"{i:02}"
        h[0][1].text = f"CHAPTER {i:02} \u00a0 / \u00a0 " + a["columnName"]
        h[1].text = ch["title"]
        body.append(h)
        place(body, ch["chapterId"], 0)
        cited: set[int] = set()
        for j, p in enumerate(ch["paragraphs"], 1):
            el = deepcopy(para)
            el.text = p["text"]
            # Cite each source once per chapter, at its first point of use.
            ids = {sid for fid in p["factIds"] for sid in a.get("citationMap", {}).get(fid, [])}
            for number, ref in enumerate(a["references"], 1):
                if ref.get("sourceId") in ids and number not in cited:
                    ET.SubElement(
                        el,
                        "a",
                        href=safe(ref["url"]),
                        style="font-size:10px;line-height:1;color:#0757B8;text-decoration:none;vertical-align:super;",
                    ).text = f"[{number}]"
                    cited.add(number)
            body.append(el)
            place(body, ch["chapterId"], j)
    if a["timeline"]:
        row = timeline[1]
        del timeline[1:]
        del timeline[0][2]
        for entry in a["timeline"]:
            line = deepcopy(row)
            line[0].text = entry["date"] + "　"
            line[0][0].text = entry["title"]
            line[1].text = entry["detail"]
            del line[2]
            timeline.append(line)
        body.append(timeline)
    if a["statistics"]:
        block = stats[0]
        row = block[2]
        del block[2]
        for i, stat in enumerate(a["statistics"]):
            if i % 3 == 0:
                group = deepcopy(row)
                del group[:]
                block.append(group)
            cell = deepcopy(row[i % 3])
            cell.attrib["style"] += "white-space:normal;overflow-wrap:anywhere;"
            if len(stat["value"]) > 4:
                cell[0].attrib["style"] += "font-size:18px;"
            if i % 3 == 0 and i:
                block[-1].attrib["style"] += "margin-top:16px;"
            cell[0].text = stat["value"]
            cell[1].text = stat["label"]
            block[-1].append(cell)
        body.append(stats)
    end[2].text = a["epilogue"]
    body.append(end)
    if a["interactionQuestion"]:
        question[1].text = a["interactionQuestion"]
        body.append(question)
    row = refs[1]
    del refs[1:]
    for i, ref in enumerate(a["references"], 1):
        line = deepcopy(row)
        line.text = f"{i}. "
        line[0].set("href", safe(ref["url"]))
        line[0].text = " · ".join(filter(None, [ref.get("publisher"), ref["title"]]))
        refs.append(line)
    body.append(refs)
    html = ET.tostring(root, encoding="unicode", method="html")
    if re.search(r"\{[^{}]+\}|<script\b", html, re.I):
        raise ValueError("unresolved template or script")
    return html


def output(r: Run, a: Data) -> Data:
    html = render(a, Path(r.s.cfg["template"]), r.s.root / "media")
    meta = {k: a[k] for k in ("title", "subtitle", "summary", "issueNo", "articleRevision")}
    write(r.path / "article.html", html)
    write(r.path / "metadata.json", meta)
    write(r.path / "preview.html", preview(html, a))
    return dict(html=digest(html), metadata=meta)


def preview(html: str, article: Data) -> str:
    from html import escape

    title = escape(article["title"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
body{{margin:0;background:#e9e6df;color:#071D49;font:14px Arial,"Microsoft YaHei",sans-serif}}
nav{{display:flex;gap:10px;align-items:center;justify-content:center;padding:13px 4px}}
button{{border:1px solid #071D49;color:#071D49;background:transparent;padding:7px 13px;
font:inherit;border-radius:4px;cursor:pointer}}
#copy{{background:#071D49;color:white}}
main{{max-width:390px;margin:0 auto 35px;box-shadow:0 5px 30px #071D4915;background:white}}
main.wide{{max-width:677px}}
</style>
<nav><button id="size">展开阅读</button><button id="copy">复制正文</button></nav>
<main>{html}</main>
<script>
const page=document.querySelector('main');
document.querySelector('#size').onclick=function(){{
 this.textContent=page.classList.toggle('wide')?'手机宽度':'展开阅读';
}};
document.querySelector('#copy').onclick=function(){{
 const range=document.createRange(), sel=getSelection();
 range.selectNodeContents(page);sel.removeAllRanges();sel.addRange(range);
 if(document.execCommand('copy')){{sel.removeAllRanges();this.textContent='已复制'}}
 else{{this.textContent='已选中 · 请手动复制'}}
}};
</script></html>"""
