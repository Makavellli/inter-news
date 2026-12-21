import json
from pathlib import Path

import pytest

from club_news.history.base import Data, Studio
from club_news.history.topics import Topic, add, discover


def test_topic(tmp_path: Path) -> None:
    def model(key: str, data: Data) -> str:
        return json.dumps(
            dict(
                scores=[100, 100, 100, 100, 100, 0],
                reason="ok",
                matches={
                    i: ("RELATED" if "队徽" in data["topic"]["title"] else "DUPLICATE")
                    for i in data["existing"]
                },
            )
        )

    s = Studio(root=tmp_path, model=model)
    ids = [
        add(s, Topic(title=t, category="CLUB_HISTORY")) for t in ("创立", "创立!", "诞生", "队徽")
    ]
    assert ids[0] == ids[1] == ids[2] != ids[3]
    assert s.index["topics"][ids[0]]["score"] == 95
    with pytest.raises(ValueError, match="SEARCH_UNAVAILABLE"):
        discover(s, "Inter")


def test_research(tmp_path: Path) -> None:
    from club_news.history.research import Run, check

    plan = dict(
        questions=[
            dict(
                questionId="Q",
                required=True,
                queries=["a", "b"],
                question="1910",
                expected="archive",
            )
        ]
    )
    clips = {k: dict(sourceId=k, group="same", type="ARCHIVE") for k in ("A", "B")}
    f = dict(
        factId="F",
        refs=["A", "B"],
        questionIds=["Q"],
        statement="10比3与赛程争议",
        core=True,
        conflict="",
        note="赛程",
    )
    archive = dict(facts=[f], missing=[])
    assert check(archive, plan, clips)["facts"][0]["verificationStatus"] == "SUPPORTED"
    f.update(conflict="dates")
    assert check(archive, plan, clips)["facts"][0]["verificationStatus"] == "DISPUTED"
    f.update(refs=["invented"])
    with pytest.raises(ValueError):
        check(archive, plan, clips)
    r = Run(
        Studio(root=tmp_path, model=lambda k, d: json.dumps(plan)),
        tmp_path / "job",
        dict(urls=[], title="test"),
    )
    assert not r.research()["passed"] and r.state["status"] == "NEEDS_RESEARCH"


def test_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from club_news.history.writing import Quality, validate_chapter, validate_outline

    sec = dict(chapterId="CH01", factIds=["F1"])
    with pytest.raises(ValueError):
        validate_outline(dict(chapters=[sec]), {"F1": {"core": True}, "F2": {"core": True}})
    with pytest.raises(ValueError):
        validate_chapter(dict(chapterId="CH01", paragraphs=[dict(factIds=["F2"])]), sec)
    monkeypatch.setattr("club_news.history.base.time.time_ns", lambda: 123)
    s = Studio(root=tmp_path, model=lambda k, d: "{bad")
    with pytest.raises(ValueError):
        s.ask("P07b", {}, Quality)
    assert len(list(s.log.rglob("*.json"))) == 2


@pytest.mark.parametrize("size", [3, 4, 6])
def test_production(size: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from club_news.history import research
    from club_news.history.base import digest, read, write
    from club_news.history.render import render
    from club_news.history.tasks import action, create, execute, run_for

    calls: list[str] = []
    labels = [f"CH{i + 1:02}" for i in range(size)]

    def source(s: Studio, urls: list[str], limit: int) -> list[Data]:
        body = "Fixture only: 1910 playoff schedule dispute and 10-3."
        write(s.root / "sources/offline.txt", body)
        return [
            dict(
                fetchStatus="SUCCESS",
                sourceId="S1",
                contentRef="sources/offline.txt",
                contentHash=digest(body),
                sourceType="ARCHIVE",
                independenceGroup="club",
                canonicalUrl="https://example.org/ref",
                title="Archive",
                url="https://example.org/ref",
            )
        ]

    monkeypatch.setattr(research, "collect", source)

    def model(key: str, d: Data) -> str:
        calls.append(key)
        if key == "P02":
            return json.dumps(dict(matches={}, scores=[90] * 6, reason="fixture"))
        if key == "P03":
            return json.dumps(
                dict(
                    questions=[
                        dict(
                            questionId="Q",
                            question="1910",
                            required=True,
                            queries=["a", "b"],
                            expected="archive",
                        )
                    ]
                )
            )
        if key == "P04":
            return json.dumps(
                dict(
                    facts=[
                        dict(
                            factId=c,
                            statement="schedule dispute",
                            refs=["S1:E1"],
                            questionIds=["Q"],
                            core=True,
                        )
                        for c in labels
                    ],
                    missing=[],
                )
            )
        if key == "P05":
            return json.dumps(
                dict(
                    title="t",
                    subtitle="s",
                    centralQuestion="q",
                    thesis="t",
                    targetCharacters=800,
                    chapters=[
                        dict(
                            chapterId=c,
                            title=c,
                            objective="o",
                            transition="n",
                            length=200,
                            factIds=[c],
                        )
                        for c in labels
                    ],
                )
            )
        if key == "P06":
            cid = d["section"]["chapterId"]
            calls.append(cid)
            if cid == labels[1] and calls.count(cid) == 1:
                raise RuntimeError("offline failure")
            return json.dumps(
                dict(
                    chapterId=cid,
                    paragraphs=[dict(text="<script>" + cid, factIds=[cid])],
                    chapterSummary=cid,
                    materialIssues=[],
                )
            )
        if key == "P07":
            return json.dumps(
                dict(
                    title="t",
                    subtitle="s",
                    historicalYear="1910",
                    historicalDate="1910",
                    archiveTag="test",
                    summary="sum",
                    prologue="p",
                    epilogue="e",
                    chapters=[
                        dict(title=c, chapterId=c, paragraphs=b["paragraphs"])
                        for c, b in zip(labels, d["drafts"], strict=True)
                    ],
                    timeline=[dict(date="1910", title="date", detail="detail", factIds=["CH01"])],
                    statistics=[dict(value="10", label="goals", factIds=["CH01"])],
                )
            )
        assert key == "P07b"
        return json.dumps(
            dict(
                passed=True,
                checks=[
                    dict(
                        code="accuracy",
                        severity="BLOCKING",
                        passed=True,
                        message="ok",
                        action="NONE",
                    )
                ],
            )
        )

    s = Studio(root=tmp_path, model=model)
    tid = add(s, Topic(title="test", category="CLUB_HISTORY"))
    key = create(s, tid, [])
    with pytest.raises(ValueError):
        create(s, tid, [])
    with pytest.raises(RuntimeError):
        execute(s, key)
    with pytest.raises(ValueError):
        action(s, key, 1, "operator", "approve", {})
    execute(s, key)
    assert calls.count("CH01") == 1 and calls.count("CH02") == 2
    p = run_for(s, key).path
    html = (p / "article.html").read_text("utf8")
    assert html.count("CHAPTER ") == size and "<script>" not in html and "&lt;script&gt;" in html
    assert "{" not in html and html.index("CH01") < html.index("CH02")
    assert "DRAFT" in html and "MILESTONES" in html and "NUMERI" in html
    draft = read(p / "article.json")
    img = dict(
        target="CH01",
        url="https://example.org/p.jpg",
        source="https://example.org/page",
        creator="test",
        license="own",
        caption="picture",
        licenseStatus="UNKNOWN",
        confirmed=True,
    )
    draft.update(assets=[img], timeline=[], statistics=[])
    clean = render(draft, Path(s.cfg["template"]))
    assert "p.jpg" not in clean and "MILESTONES" not in clean and "NUMERI" not in clean
    img.update(licenseStatus="APPROVED")
    assert "p.jpg" in render(draft, Path(s.cfg["template"]))
    img.update(url="javascript:evil()")
    with pytest.raises(ValueError):
        render(draft, Path(s.cfg["template"]))
    if size == 4:
        from club_news.history.writing import Article

        manuscript = {k: draft[k] for k in Article.model_fields}
        manuscript["epilogue"] = "此时比分还是零比零。"
        img.update(url="https://example.org/p.jpg", afterParagraph=0, detail="archive <test>")
        before = calls.copy()
        action(s, key, 1, "desk", "revise", dict(article=manuscript, assets=[img]))
        execute(s, key, proof_only=True)
        proof = run_for(s, key).path
        assert calls == before and s.index["tasks"][key]["status"] == "PROOF_READY"
        assert not read(proof / "quality-report.json")["passed"]
        proof_html = (proof / "article.html").read_text("utf8")
        assert proof_html.index("p.jpg") < proof_html.index("&lt;script&gt;CH01")
        assert "archive &lt;test&gt;" in proof_html and "ARCHIVE · 01" in proof_html
        assert read(proof / "image-plan.json")[1]["attached"] == ["picture"]
        assert "此时比分" in proof_html and "此时比分" not in html
        with pytest.raises(ValueError):
            action(s, key, 2, "desk", "approve", {})
        execute(s, key)
        assert calls == [*before, "P07b"]
        assert s.index["tasks"][key]["status"] == "REVIEW_REQUIRED"
        assert "此时比分" in (proof / "article.html").read_text("utf8")
        return
    action(s, key, 1, "operator", "approve", {})
    assert "VOL. 001" in (p / "approved/article.html").read_text("utf8")
    action(s, key, 1, "operator", "revise", dict(rewrite="CH02"))
    with pytest.raises(ValueError):
        action(s, key, 1, "operator", "approve", {})
    execute(s, key)
    assert calls.count("CH02") == 3 and calls.count("P07b") == 2 and calls.count("P04") == 1
    action(s, key, 2, "operator", "approve", {})
    assert s.index["issue"] == 1
    if size == 6:
        from club_news.history.research import Fact

        facts = [
            {k: v for k, v in f.items() if k in Fact.model_fields}
            for f in read(p / "facts.json")["facts"]
        ]
        facts[0]["statement"] = "corrected observation"
        action(s, key, 2, "editor", "revise", dict(facts=dict(facts=facts, missing=[])))
        execute(s, key)
        assert calls.count("P05") == 2 and calls.count("P07b") == 3
        assert s.index["tasks"][key]["status"] == "REVIEW_REQUIRED"
        assert read(p / "facts.json")["facts"][0]["statement"] != "corrected observation"
        action(s, key, 3, "editor", "rerender", {})
        assert read(run_for(s, key).path / "quality-report.json")["reviewedRevision"] == 3
        assert calls.count("P07b") == 3
        (run_for(s, key).path / "article.html").write_text("changed", encoding="utf8")
        with pytest.raises(ValueError, match="modified"):
            action(s, key, 4, "editor", "approve", {})
        return
    action(
        s,
        key,
        2,
        "operator",
        "publish-confirm",
        dict(link="https://example.org/published", publishedAt="2020-01-01T00:00:00+00:00"),
    )
    assert s.index["topics"][tid]["status"] == "PUBLISHED"


def test_history_media(tmp_path: Path) -> None:
    import base64
    import hashlib
    from xml.etree import ElementTree as ET

    from club_news.history.render import Asset, image_src, picture, placements

    content = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV70AAAAASUVORK5CYII="
    )
    name = hashlib.sha256(content).hexdigest() + ".png"
    (tmp_path / name).write_bytes(content)
    a = Asset(target="COVER", media=name, caption="test", licenseStatus="APPROVED", confirmed=True)
    assert image_src(a, tmp_path).startswith("data:image/png;base64,")
    art = a.model_copy(
        update=dict(creator="studio", license="internal", illustration=True, internalCredit=True)
    )
    frame = ET.Element("section")
    picture(frame, art, 1, tmp_path)
    assert "".join(frame.itertext()) == "ILLUSTRATION · 01test"
    picture(frame, art.model_copy(update=dict(source="https://example.org/art")), 2, tmp_path)
    assert "studio · internal" in "".join(frame.itertext())
    (tmp_path / name).write_bytes(content + b"changed")
    with pytest.raises(ValueError, match="digest"):
        image_src(a, tmp_path)
    with pytest.raises(ValueError):
        Asset.model_validate(a.model_dump() | {"media": "../outside.png"})
    with pytest.raises(ValueError, match="outside"):
        placements(dict(chapters=[], assets=[a.model_dump() | {"afterParagraph": 2}]))
    assert not placements(dict(chapters=[], assets=[a.model_dump() | {"confirmed": False}]))
    sample = dict(chapters=[], assets=[a.model_dump() | {"licenseStatus": "PROOF_ONLY"}])
    assert not placements(sample)
    assert placements(dict(**sample, proofOnly=True))
    assert not placements(dict(**sample, proofOnly=True, issueNo=1))


def test_reader_copy_blocks_research_asides(tmp_path: Path) -> None:
    from club_news.history.writing import reader_checks

    patterns = Studio(root=tmp_path).cfg["editorialChecks"]
    text = "分钟口径的差异提醒读者：即便同一组官方材料，细节也可能并不齐整。"  # noqa: RUF001
    article = dict(
        title="米利托",
        epilogue=text,
        chapters=[
            dict(title="锡耶纳", chapterId="CH02", paragraphs=[dict(text="下半场米利托进球。")])
        ],
    )
    checks = reader_checks(article, patterns)
    assert len(checks) == 1 and checks[0]["severity"] == "BLOCKING"
    article["epilogue"] = "前面有米利托。"
    assert reader_checks(article, patterns) == []


def test_concurrent_selection(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from club_news.history.tasks import create

    s = Studio(root=tmp_path)
    s.index["topics"]["topic"] = dict(
        title="A", angle="", category="CLUB_HISTORY", urls=[], status="READY"
    )
    s.save()

    def compete(i: int) -> str:
        try:
            return create(Studio(root=tmp_path), "topic", [])
        except ValueError:
            return "busy"

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(compete, range(2))).count("busy") == 1
    assert len(Studio(root=tmp_path).index["tasks"]) == 1


def test_fixed_and_search(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from club_news.history import topics
    from club_news.history.base import write
    from club_news.history.sources import parse

    seen = []

    class Gateway:
        def search(self, query: str, limit: int) -> list[str]:
            seen.append(query)
            return ["https://example.org"]

    def material(s: Studio, urls: list[str], limit: int) -> list[Data]:
        body = "archive " * 20
        title, text, _ = parse("<article><h1>Title</h1><p>" + body + "</p></article>")
        write(s.root / "sources/test.txt", text)
        return [
            dict(
                title=title,
                url=urls[0],
                sourceId="id",
                fetchStatus="SUCCESS",
                contentRef="sources/test.txt",
            )
        ]

    monkeypatch.setattr(topics, "collect", material)

    def model(key: str, d: Data) -> str:
        if key == "P01":
            return json.dumps(
                dict(topics=[dict(title="First", category="CLUB_HISTORY", excerpt="archive")])
            )
        return json.dumps(dict(matches={}, scores=[90] * 6, reason="fixture"))

    s = Studio(root=tmp_path, model=model)
    assert len(discover(s, "seed", Gateway())) == 1 and len(seen) == 2
    assert not discover(s)
    with pytest.raises(ValueError):
        parse("<article>snippet</article>")


def test_missing_and_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from club_news.history import research

    calls: list[str] = []

    class Gateway:
        def search(self, query: str, limit: int) -> list[str]:
            calls.append(query)
            return ["https://example.org"]

    plan = dict(
        questions=[
            dict(
                questionId="Q",
                question="1910 schedule",
                required=True,
                queries=["en", "it"],
                expected="archive",
            )
        ]
    )
    s = Studio(root=tmp_path, model=lambda k, d: json.dumps(plan))
    monkeypatch.setattr(
        research, "collect", lambda s, urls, limit: [dict(url=urls[0], fetchStatus="FAILED")]
    )
    r = research.Run(s, tmp_path / "job", dict(title="1910", urls=[]))
    assert not r.research(Gateway())["passed"]
    assert calls == ["en", "it", "en"]
    assert r.state["status"] == "NEEDS_RESEARCH"
    assert not (r.path / "outline.json").exists()
