from collections import Counter
from functools import partial
from typing import Annotated, Literal

from pydantic import Field

from .base import Data, Schema, Text, read, write
from .research import Run, Strings, unique


class Section(Schema):
    chapterId: Annotated[str, Field(pattern=r"^CH[0-9]{1,3}$")]
    title: Text
    objective: Text
    transition: str
    length: Annotated[int, Field(gt=0)]
    factIds: Strings


class Outline(Schema):
    title: Text
    subtitle: Text
    thesis: Text
    centralQuestion: Text
    targetCharacters: Annotated[int, Field(gt=0)]
    chapters: Annotated[list[Section], Field(min_length=1, max_length=30)]


class Paragraph(Schema):
    text: Text
    factIds: Strings


class Body(Schema):
    chapterId: Text
    paragraphs: Annotated[list[Paragraph], Field(min_length=1)]


class Chapter(Body):
    chapterSummary: Text
    materialIssues: list[Text]


class Edited(Body):
    chapterSummary: str = ""
    title: Text


class Milestone(Schema):
    date: Text
    title: Text
    detail: Text
    factIds: Strings


class Stat(Schema):
    value: Text
    label: Text
    factIds: Strings


class Article(Schema):
    title: Text
    subtitle: Text
    summary: Text
    historicalYear: Text
    historicalDate: Text
    archiveTag: Text
    prologue: Text
    epilogue: Text
    interactionQuestion: str = ""
    chapters: list[Edited]
    timeline: list[Milestone] = Field(default_factory=list)
    statistics: list[Stat] = Field(default_factory=list)


class Finding(Schema):
    code: Text
    severity: Literal["BLOCKING", "WARNING"]
    passed: bool
    message: Text
    chapterId: str = ""
    action: Literal["RESEARCH", "REWRITE", "NONE"]


class Quality(Schema):
    passed: bool
    checks: Annotated[list[Finding], Field(min_length=1)]


def validate_outline(outline: Data, facts: Data) -> Data:
    unique(outline["chapters"], "chapterId")
    refs = [i for sec in outline["chapters"] for i in sec["factIds"]]
    core = {i for i, f in facts.items() if f["core"]}
    if len(set(refs)) != len(refs) or not core <= set(refs) <= facts.keys():
        raise ValueError("invalid or incomplete outline facts")
    return outline


def validate_chapter(ch: Data, sec: Data) -> Data:
    ids = {i for p in ch["paragraphs"] for i in p["factIds"]}
    if ch["chapterId"] != sec["chapterId"] or ids != set(sec["factIds"]):
        raise ValueError("chapter references must exactly cover " + str(sec["factIds"]))
    return ch


def validate_article(article: Data, outline: Data) -> Data:
    ids = set()
    for ch, sec in zip(article["chapters"], outline["chapters"], strict=True):
        validate_chapter(ch, sec)
        ids.update(sec["factIds"])
    for item in article["timeline"] + article["statistics"]:
        if not ids.issuperset(item["factIds"]):
            raise ValueError("unreferenced statistics")
    return article


def quality(r: Run, data: Data) -> Data:
    q = r.s.ask("P07b", data, Quality)
    texts = [p["text"] for c in data["article"]["chapters"] for p in c["paragraphs"]]
    for text, count in Counter(texts).items():
        if count > 1:
            q["checks"].append(
                dict(
                    code="REPETITION",
                    severity="WARNING",
                    passed=False,
                    message=text,
                    chapterId="",
                    action="REWRITE",
                )
            )
    if any(not x["passed"] and x["severity"] == "BLOCKING" for x in q["checks"]):
        q["passed"] = False
    if any(not x["passed"] and x["action"] == "RESEARCH" for x in q["checks"]):
        q["passed"] = False
    q["articleRevision"] = int(r.path.name)
    return q


def edit_article(r: Run, context: Data, outline: Data) -> Data:
    return validate_article(r.s.ask("P07", context, Article), outline)


def compose(r: Run, report: Data, assets: list[Data]) -> Data | None:
    if not report["passed"]:
        r.status("NEEDS_RESEARCH")
        return None
    facts = {
        f["factId"]: f
        for f in report["facts"]
        if f["verificationStatus"] in ("VERIFIED", "SUPPORTED", "DISPUTED") and f["evidence"]
    }
    data = dict(topic=r.topic, facts=facts)
    edits = r.state.get("edits", {})

    def plan() -> Data:
        o = (
            Outline.model_validate(edits["outline"]).model_dump()
            if "outline" in edits
            else r.s.ask("P05", data, Outline)
        )
        return validate_outline(o, facts)

    outline = r.step("outline", dict(**data, edit=edits.get("outline")), plan)
    feedback: list[Data] = []
    drafts: Data = {}
    for attempt in range(r.s.cfg["maxRepairRounds"] + 1):
        summaries: list[str] = []
        for sec in outline["chapters"]:
            cid = sec["chapterId"]
            fix = [x for x in feedback if x["chapterId"] == cid]
            if not attempt or (fix and cid not in edits):
                payload = dict(
                    outline=outline,
                    section=sec,
                    facts={i: facts[i] for i in sec["factIds"]},
                    previous=summaries.copy(),
                    corrections=fix,
                    old=drafts.get(cid),
                )

                def chapter(p: Data = payload, c: str = cid) -> Data:
                    draft = (
                        Chapter.model_validate(edits[c]).model_dump()
                        if c in edits
                        else r.s.ask("P06", p, Chapter)
                    )
                    return validate_chapter(draft, p["section"])

                name = f"repair/{attempt}/{cid}" if attempt else f"chapters/{cid}"
                drafts[cid] = r.step(name, dict(**payload, edit=edits.get(cid)), chapter)
            if drafts[cid]["materialIssues"]:
                r.status("NEEDS_RESEARCH", missing=drafts[cid]["materialIssues"])
                return None
            summaries.append(drafts[cid]["chapterSummary"])
        context = dict(
            outline=outline, drafts=list(drafts.values()), facts=facts, corrections=feedback
        )
        prefix = f"editing/{attempt}"
        article = r.step(
            prefix + "-article",
            context,
            partial(edit_article, r, context, outline),
        )
        pages = read(r.path / "sources.json")["pages"]
        used = {i for sec in outline["chapters"] for i in sec["factIds"]}
        sources = {e["sourceId"] for i in used for e in facts[i]["evidence"]}
        refs = {
            p["sourceId"]: dict(sourceId=p["sourceId"], title=p["title"], url=p["canonicalUrl"])
            for p in pages
            if p.get("sourceId") in sources
        }
        if not sources or refs.keys() != sources:
            raise ValueError("missing source")
        cfg = r.s.cfg
        result = dict(
            **article,
            references=list(refs.values()),
            schemaVersion="1.0",
            templateId=cfg["templateId"],
            columnName=cfg["columnName"],
            category=cfg["categories"][r.topic["category"]],
            issueNo=None,
            articleRevision=int(r.path.name),
            assets=assets,
        )
        audit = dict(article=result, facts=facts)
        q = r.step(prefix + "-review", audit, partial(quality, r, audit))
        write(r.path / "quality-report.json", q)
        write(r.path / "article.json", result)
        if q["passed"]:
            return result
        feedback = [
            x
            for x in q["checks"]
            if not x["passed"] and (x["severity"] == "BLOCKING" or x["action"] == "RESEARCH")
        ]
        if any(x["action"] == "RESEARCH" for x in feedback):
            r.status("NEEDS_RESEARCH", missing=feedback)
            return None
    r.status("FAILED", error="REWRITE_REQUIRED")
    return None
