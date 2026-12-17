from pathlib import Path
from uuid import uuid4

from .base import Data, Studio, locked, now, read, write
from .research import Run


def refresh(s: Studio) -> None:
    if s.catalog.exists():
        s.index = read(s.catalog)


def create(s: Studio, tid: str, urls: list[str], brief: str = "") -> str:
    with locked(s.root):
        refresh(s)
        topic = s.index["topics"][tid]
        if topic["status"] != "READY":
            raise ValueError("select a READY topic")
        key = uuid4().hex
        data = dict(
            title=topic["title"],
            category=topic["category"],
            angle=brief or topic["angle"],
            urls=list(dict.fromkeys(urls + topic["urls"])),
        )
        task = dict(
            taskId=key,
            topicId=tid,
            revision=1,
            status="CREATED",
            input=data,
            events=[dict(action="select", at=now())],
        )
        s.index["tasks"][key] = task
        topic["status"] = "IN_PROGRESS"
        s.save()
        return key


def folder(s: Studio, t: Data) -> Path:
    return s.root / str(t["topicId"]) / str(t["taskId"])


def run_for(s: Studio, key: str) -> Run:
    t = s.index["tasks"][key]
    return Run(s, folder(s, t) / str(t["revision"]), t["input"])


def editorial_edit(old: Run, changes: Data) -> Data:
    """Bind a human edited manuscript to the frozen research, never import its review."""
    from .render import Asset, placements
    from .writing import Article, Outline, validate_article, validate_outline

    article = Article.model_validate(changes["article"]).model_dump()
    outline = Outline.model_validate(
        changes.get("outline", read(old.path / "outline.json"))
    ).model_dump()
    facts = {
        f["factId"]: f
        for f in read(old.path / "facts.json")["facts"]
        if f["verificationStatus"] in {"VERIFIED", "SUPPORTED", "DISPUTED"} and f["evidence"]
    }
    validate_outline(outline, facts)
    validate_article(article, outline)
    assets = [
        Asset.model_validate(a).model_dump()
        for a in changes.get("assets", read(old.path / "assets.json"))
    ]
    placements(dict(**article, assets=assets, proofOnly=True))
    outline.update(title=article["title"], subtitle=article["subtitle"])
    edit: Data = dict(article=article, outline=outline, assets=assets)
    for sec, ch in zip(outline["chapters"], article["chapters"], strict=True):
        sec["title"] = ch["title"]
        edit[ch["chapterId"]] = dict(
            chapterId=ch["chapterId"],
            paragraphs=ch["paragraphs"],
            chapterSummary=ch["chapterSummary"] or ch["title"],
            materialIssues=[],
        )
    return edit


def revise(s: Studio, t: Data, changes: Data, actor: str) -> None:
    """Call under the task and catalogue locks. Retain immutable earlier directories."""
    import shutil

    old = run_for(s, t["taskId"])
    if "article" in changes:
        changes = editorial_edit(old, changes)
    new = old.path.with_name(str(t["revision"] + 1))
    while new.exists():
        new = new.with_name(str(int(new.name) + 1))
    new.mkdir(parents=True)
    state = old.state
    edits = state.setdefault("edits", {})
    if "article" in changes:
        edits = {k: v for k, v in edits.items() if not k.startswith("CH")}
    elif not changes.keys() <= {"assets", "layout"}:
        edits.pop("article", None)
    if "urls" in changes:
        t["input"]["urls"] = list(dict.fromkeys(changes["urls"] + t["input"]["urls"]))
        edits.pop("facts", None)
    else:
        for p in old.path.rglob("*.json"):
            rel = p.relative_to(old.path)
            if "article" in changes and rel.parts[0] in {"chapters", "editing", "repair"}:
                continue
            if rel.parts[0] in {
                "research",
                "chapters",
                "editing",
                "repair",
                "outline.json",
                "research-plan.json",
                "sources.json",
                "facts.json",
            }:
                (new / rel.parent).mkdir(exist_ok=True, parents=True)
                shutil.copyfile(p, new / rel)
    if "article" not in changes and any(k.startswith("CH") for k in changes):
        ids = {c["chapterId"] for c in read(old.path / "outline.json")["chapters"]}
        if not ids.issuperset(changes):
            raise ValueError("unknown chapter")
    if "rewrite" in changes:
        cid = changes["rewrite"]
        if not any(x["chapterId"] == cid for x in read(old.path / "outline.json")["chapters"]):
            raise ValueError("invalid chapter")
        edits.pop(cid, None)
    if "facts" in changes or "urls" in changes:
        edits.pop("outline", None)
    edits.update({k: v for k, v in changes.items() if k not in ("rewrite", "urls")})
    for n in state["nodes"]:
        name = n["node"]
        stale = (
            "urls" in changes
            or ("article" in changes and (name == "outline" or name.startswith("chapters/")))
            or name == "chapters/" + changes.get("rewrite", "")
            or (name.startswith(("editing/", "repair/")) and "assets" not in changes)
            or ("facts" in changes and (name == "outline" or name.startswith("chapters/")))
            or name == "render"
        )
        if stale and n["status"] == "SUCCESS":
            n["status"] = "STALE"
    t.update(revision=int(new.name), status="CREATED")
    t.pop("seal", None)
    t.pop("approvedSeal", None)
    t["events"].append(
        dict(
            action="revise",
            previousRevision=int(old.path.name),
            actor=actor,
            changes=list(changes),
            revision=t["revision"],
            at=now(),
        )
    )
    write(
        new / "run-summary.json",
        dict(status="CREATED", topic=t["input"], nodes=state["nodes"], edits=edits),
    )
    s.save()


def seal(r: Run) -> str:
    from .base import digest

    files = [
        "article.json",
        "quality-report.json",
        "assets.json",
        "facts.json",
        "sources.json",
        "outline.json",
        "article.html",
        "metadata.json",
        "preview.html",
    ]
    return digest({name: (r.path / name).read_bytes().decode("utf8") for name in files})


def approved_seal(path: Path) -> str:
    from .base import digest

    return digest({p.name: p.read_bytes().hex() for p in path.iterdir() if p.is_file()})


def execute(s: Studio, key: str, *, proof_only: bool = False) -> None:
    from .render import Asset, output
    from .research import Archive, check, excerpts
    from .writing import compose

    with locked(folder(s, s.index["tasks"][key])):
        with locked(s.root):
            refresh(s)
            t = s.index["tasks"][key]
            if t["status"] not in {"CREATED", "FAILED", "RUNNING", "NEEDS_RESEARCH", "PROOF_READY"}:
                raise ValueError("create a revision first")
            t["status"] = "RUNNING"
            s.save()
        r = run_for(s, key)
        signature = None
        try:
            report = read(r.path / "facts.json") if proof_only else r.research()
            edits = r.state.get("edits", {})
            if proof_only:
                original = excerpts(s, read(r.path / "sources.json")["pages"])
                for f in report["facts"]:
                    if [original[k] for k in dict.fromkeys(f["refs"])] != f["evidence"]:
                        raise ValueError("proof evidence mismatch")
            if "facts" in edits:
                clips = excerpts(s, read(r.path / "sources.json")["pages"])
                report = check(
                    Archive.model_validate(edits["facts"]).model_dump(),
                    read(r.path / "research-plan.json"),
                    clips,
                )
                report["sourceCount"] = len({c["sourceId"] for c in clips.values()})
                report["belowPreferred"] = report["sourceCount"] < s.cfg["minPreferredSources"]
                write(r.path / "facts.json", report)
            assets = [Asset.model_validate(a).model_dump() for a in edits.get("assets", [])]
            write(r.path / "assets.json", assets)
            selected = [
                a
                for a in assets
                if a["confirmed"]
                and (
                    a["licenseStatus"] == "APPROVED"
                    or (proof_only and a["licenseStatus"] == "PROOF_ONLY" and a["media"])
                )
            ]
            article = compose(r, report, selected, proof_only=proof_only)
            if article:
                if any(
                    a["target"] not in {"COVER", *[c["chapterId"] for c in article["chapters"]]}
                    for a in selected
                ):
                    raise ValueError("bad asset target")
                r.step("render", article, lambda: output(r, article))
                signature = seal(r)
                r.status("PROOF_READY" if proof_only else "REVIEW_REQUIRED", missing=[], error=None)
        except Exception as e:
            r.status("FAILED", error=str(e)[:400])
            raise
        finally:
            with locked(s.root):
                refresh(s)
                s.index["tasks"][key].update(status=r.state["status"], seal=signature)
                s.save()


def action(s: Studio, key: str, revision: int, actor: str, operation: str, changes: Data) -> None:
    from datetime import datetime

    from .render import output, safe

    if not actor.strip():
        raise ValueError("actor required")
    with locked(folder(s, s.index["tasks"][key])), locked(s.root):
        refresh(s)
        t = s.index["tasks"][key]
        status = t["status"]
        if t["revision"] != revision or status in {"CANCELLED", "PUBLISHED"}:
            raise ValueError("closed or stale revision")
        r = run_for(s, key)
        topic = s.index["topics"][t["topicId"]]
        if operation == "revise":
            if "article" in changes:
                if not changes.keys() <= {"article", "outline", "assets"}:
                    raise ValueError("unexpected manuscript fields")
            elif len(changes) != 1 or not all(
                k in {"outline", "facts", "assets", "urls", "rewrite"} or k.startswith("CH")
                for k in changes
            ):
                raise ValueError("specify one edit")
            revise(s, t, changes, actor)
            return
        if operation == "cancel":
            topic["status"] = "READY"
            t["status"] = "CANCELLED"
        else:
            if (
                status not in {"REVIEW_REQUIRED", "APPROVED"}
                or not t.get("seal")
                or seal(r) != t["seal"]
            ):
                raise ValueError("not reviewed or files modified")
            q = read(r.path / "quality-report.json")
            if not q["passed"] or q["articleRevision"] != revision:
                raise ValueError("review blocked")
            if operation == "rerender":
                # Reuse the semantic review only for identical, sealed text and assets.
                article = read(r.path / "article.json")
                assets = read(r.path / "assets.json")
                revise(s, t, {"layout": True}, actor)
                r = run_for(s, key)
                revision = t["revision"]
                article["articleRevision"] = revision
                q["reviewedRevision"] = q.get("reviewedRevision", q["articleRevision"])
                q["articleRevision"] = revision
                for name, data in (
                    ("quality-report", q),
                    ("article", article),
                    ("assets", assets),
                ):
                    write(r.path / (name + ".json"), data)
                r.step("render", article, lambda: output(r, article))
                t.update(status="REVIEW_REQUIRED", seal=seal(r))
            elif operation == "approve" and status == "REVIEW_REQUIRED":
                if not t.get("issueNo"):
                    s.index["issue"] = max(s.index["issue"], s.cfg["lastIssued"]) + 1
                    t["issueNo"] = s.index["issue"]
                    # Reserve in the atomic catalogue before exporting any numbered file.
                    s.save()
                article = read(r.path / "article.json")
                from .render import render

                if render(article, Path(s.cfg["template"]), s.root / "media") != (
                    r.path / "article.html"
                ).read_text("utf8"):
                    raise ValueError("template changed; submit a revision")
                article["issueNo"] = t["issueNo"]
                # Freeze numbered copy separately, retaining the reviewed draft.
                numbered = Run(s, r.path / "approved", t["input"])
                output(numbered, article)
                write(numbered.path / "article.json", article)
                write(numbered.path / "quality-report.json", q)
                t["approvedSeal"] = approved_seal(numbered.path)
                t["status"] = "APPROVED"
            elif operation == "publish-confirm" and status == "APPROVED":
                if approved_seal(r.path / "approved") != t["approvedSeal"]:
                    raise ValueError("approved files modified")
                stamp = datetime.fromisoformat(changes["publishedAt"])
                if stamp.tzinfo is None or stamp > datetime.fromisoformat(now()):
                    raise ValueError("provide actual timestamp with timezone")
                t.update(
                    status="PUBLISHED", publishedAt=stamp.isoformat(), link=safe(changes["link"])
                )
                topic["status"] = "PUBLISHED"
            else:
                raise ValueError("invalid transition")
        t["events"].append(
            dict(
                action=operation,
                actor=actor,
                at=now(),
                revision=revision,
                issueNo=t.get("issueNo"),
                details=changes,
            )
        )
        s.save()
        r.status(t["status"])
