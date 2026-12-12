"""Expand the supplied V2 master. No model-generated markup."""

import re
from copy import deepcopy
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .base import Data, Schema, Text, digest, write
from .research import Run


class Asset(Schema):
    target: Text
    url: str = ""
    caption: Text
    licenseStatus: Literal["UNKNOWN", "APPROVED", "REJECTED"]
    confirmed: bool = False
    creator: str = ""
    license: str = ""
    source: str = ""
    illustration: bool = False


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


def pictures(parent: ET.Element, assets: list[Data], target: str) -> None:
    for item in assets:
        a = Asset.model_validate(item)
        if a.target != target or a.licenseStatus != "APPROVED" or not a.confirmed:
            continue
        if not a.creator.strip() or not a.license.strip():
            raise ValueError("missing attribution")
        ET.SubElement(
            parent, "img", src=safe(a.url), alt=a.caption, style="width:100%;height:auto;"
        )
        line = ET.SubElement(parent, "p", style="font-size:12px;color:#665C48;text-align:center;")
        line.text = ("示意图 · " if a.illustration else "") + a.caption + " · "
        ET.SubElement(line, "a", href=safe(a.source)).text = a.creator + " · " + a.license


def render(a: Data, template: Path) -> str:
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
    assets = a["assets"]
    pictures(cover, assets, "COVER")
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
        for p in ch["paragraphs"]:
            el = deepcopy(para)
            el.text = p["text"]
            body.append(el)
        pictures(body, assets, ch["chapterId"])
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
        line[0].text = ref["title"]
        refs.append(line)
    body.append(refs)
    html = ET.tostring(root, encoding="unicode", method="html")
    if re.search(r"\{[^{}]+\}|<script\b", html, re.I):
        raise ValueError("unresolved template or script")
    return html


def output(r: Run, a: Data) -> Data:
    html = render(a, Path(r.s.cfg["template"]))
    meta = {k: a[k] for k in ("title", "subtitle", "summary", "issueNo", "articleRevision")}
    write(r.path / "article.html", html)
    write(r.path / "metadata.json", meta)
    write(
        r.path / "preview.html",
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<button onclick="const r=document.createRange();'
        "r.selectNodeContents(document.querySelector("
        + "'main'"
        + "));getSelection().removeAllRanges();getSelection().addRange(r);document.execCommand("
        + "'copy'"
        + ')">复制正文</button><main style="max-width:390px;margin:auto">'
        + html
        + "</main>",
    )
    return dict(html=digest(html), metadata=meta)
