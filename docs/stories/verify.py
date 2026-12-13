"""Offline verification of completed trials. Run from repository root."""

import sys
from collections import Counter
from pathlib import Path

from club_news.history.base import Studio, read
from club_news.history.render import render
from club_news.history.research import excerpts
from club_news.history.tasks import run_for, seal
from club_news.history.writing import validate_article, validate_outline


def verify(path: Path) -> None:
    studio = Studio(root=path)
    assert studio.index["tasks"], "empty trial directory"
    for key, task in studio.index["tasks"].items():
        run = run_for(studio, key)
        assert task["status"] in {"REVIEW_REQUIRED", "PROOF_READY"} and seal(run) == task["seal"]
        a = read(run.path / "article.json")
        q = read(run.path / "quality-report.json")
        facts = read(run.path / "facts.json")["facts"]
        clips = excerpts(studio, read(run.path / "sources.json")["pages"])
        assert all(clips[ref] in f["evidence"] for f in facts for ref in f["refs"])
        outline = read(run.path / "outline.json")
        validate_outline(outline, {f["factId"]: f for f in facts})
        validate_article(a, outline)
        assert a["articleRevision"] == q["articleRevision"] == task["revision"]
        if task["status"] == "PROOF_READY":
            assert not q["passed"] and q["semanticReview"] == "PENDING"
        else:
            assert q["passed"]
        assert not a["issueNo"]
        assert render(a, Path(studio.cfg["template"]), studio.root / "media") == (
            run.path / "article.html"
        ).read_text("utf8")
        assert all(x["passed"] or x["severity"] != "BLOCKING" for x in q["checks"])
        print(
            key,
            task["status"],
            a["title"],
            len(a["chapters"]),
            len(a["assets"]),
            Counter(f["verificationStatus"] for f in facts),
        )
    records = [read(p) for p in studio.root.glob("**/calls/*.json")]
    print(
        Counter(c.get("model") for c in records),
        sum((c.get("response", {}).get("usage") or {}).get("total_tokens", 0) for c in records),
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
