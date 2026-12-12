from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from pydantic import Field

from .base import Data, Schema, Studio, Text, digest, now, read, write
from .sources import Search, SearchProvider, collect

type Strings = Annotated[list[Text], Field(min_length=1)]


class Question(Schema):
    questionId: Text
    question: Text
    required: bool
    queries: Annotated[list[Text], Field(min_length=2)]
    expected: Text


class Plan(Schema):
    questions: Annotated[list[Question], Field(min_length=1, max_length=10)]


class Fact(Schema):
    factId: Text
    statement: Text
    questionIds: Strings
    core: bool
    refs: list[Text]
    conflict: str = ""
    date: str = ""
    note: str = ""
    rejected: bool = False


class Archive(Schema):
    facts: list[Fact]
    missing: list[Text]


def unique(items: list[Data], field: str) -> set[str]:
    ids = {x[field] for x in items}
    if len(items) != len(ids):
        raise ValueError("duplicate " + field)
    return ids


def check(archive: Data, plan: Data, clips: Data) -> Data:
    facts = archive["facts"]
    unique(facts, "factId")
    questions = unique(plan["questions"], "questionId")
    required = {q["questionId"] for q in plan["questions"] if q["required"]}
    if not required or not questions.issuperset(archive["missing"]):
        raise ValueError("invalid required question IDs")
    covered = set()
    accepted = []
    for f in facts:
        if not questions.issuperset(f["questionIds"]) or not clips.keys() >= set(f["refs"]):
            raise ValueError("unknown question or evidence ID")
        evidence = [clips[k] for k in dict.fromkeys(f["refs"])]
        groups = {e["group"] for e in evidence}
        primary = any(e["type"] == "PRIMARY_RECORD" for e in evidence)
        verified = primary or len(groups) >= 2
        if f.get("rejected"):
            status = "REJECTED"
        elif f["conflict"]:
            group_refs = {
                k
                for other in facts
                if other["conflict"] == f["conflict"]
                for k in other["refs"]
                if k in clips
            }
            f["conflictRefs"] = sorted(group_refs)
            status = (
                "DISPUTED"
                if evidence and len({clips[k]["sourceId"] for k in group_refs}) >= 2 and f["note"]
                else "UNVERIFIED"
            )
        elif not evidence:
            status = "UNVERIFIED"
        else:
            status = "VERIFIED" if verified else "SUPPORTED"
        f.update(
            verificationStatus=status,
            evidence=evidence,
            reason=dict(primary=primary, groups=sorted(groups), conflict=f["conflict"]),
        )
        if status not in ("UNVERIFIED", "REJECTED"):
            covered.update(f["questionIds"])
            accepted.append(f)
    gaps = (required - covered) | set(archive["missing"])
    for f in facts:
        if f["core"] and f["verificationStatus"] in ("UNVERIFIED", "REJECTED"):
            gaps.update(f["questionIds"])
    return dict(
        facts=facts, missing=sorted(gaps), passed=not gaps and any(f["core"] for f in accepted)
    )


def excerpts(s: Studio, pages: list[Data]) -> Data:
    clips: Data = {}
    seen = set()
    for p in pages:
        if (
            p["fetchStatus"] != "SUCCESS"
            or p["contentHash"] in seen
            or p["sourceType"]
            not in {"PRIMARY_RECORD", "CLUB_OFFICIAL", "ARCHIVE", "MEDIA", "FEDERATION"}
        ):
            continue
        seen.add(p["contentHash"])
        body = (s.root / p["contentRef"]).read_bytes().decode("utf8")
        if digest(body) != p["contentHash"]:
            raise ValueError("source hash mismatch")
        for i, m in enumerate(re.finditer(r".{1,420}(?:\s|$)|.{420}", body, re.S)):
            eid = f"E{i + 1}"
            clips[p["sourceId"] + ":" + eid] = dict(
                sourceId=p["sourceId"],
                evidenceId=eid,
                start=m.start(),
                end=m.end(),
                excerpt=m.group(),
                group=p["independenceGroup"],
                type=p["sourceType"],
            )
    return clips


class Run:
    def __init__(self, s: Studio, path: Path, topic: Data):
        self.s = s
        self.path = path
        self.topic = topic
        s.log = path
        self.file = path / "run-summary.json"
        self.state: Data = (
            read(self.file) if self.file.exists() else dict(nodes=[], status="CREATED", topic=topic)
        )

    def status(self, status: str, **fields: object) -> None:
        self.state.update(status=status, updatedAt=now(), **fields)
        self.state["callsInRevision"] = len(list((self.path / "calls").glob("*.json")))
        self.state["fetchesThisRun"] = self.s.fetches
        write(self.file, self.state)

    def step(self, name: str, inputs: Data, fn: Callable[[], Data]) -> Data:
        out = self.path / (name + ".json")
        h = digest(inputs)
        runs = self.state["nodes"]
        prior = [n for n in runs if n["node"] == name]
        if prior:
            last = prior[-1]
            if last["status"] == "SUCCESS" and last["inputHash"] == h and out.exists():
                value: Data = read(out)
                if digest(value) != last["outputHash"]:
                    raise ValueError("artifact changed outside revision")
                return value
            if last["status"] == "RUNNING":
                last.update(status="FAILED", finishedAt=now(), errorCode="INTERRUPTED")
        record: Data = dict(
            node=name,
            inputHash=h,
            status="RUNNING",
            attempt=len(prior) + 1,
            startedAt=now(),
            outputRef=name + ".json",
        )
        runs.append(record)
        self.status("RUNNING", node=name)
        try:
            result = fn()
            write(out, result)
            record.update(status="SUCCESS", outputHash=digest(result), finishedAt=now())
            self.status("RUNNING")
            return result
        except Exception as e:
            record.update(
                status="FAILED",
                errorCode=type(e).__name__,
                errorMessage=str(e)[:400],
                finishedAt=now(),
            )
            self.status("FAILED")
            raise

    def research(self, provider: SearchProvider | None = None) -> Data:
        s = self.s

        def make_plan() -> Data:
            result = s.ask("P03", self.topic, Plan)
            unique(result["questions"], "questionId")
            if not any(q["required"] for q in result["questions"]):
                raise ValueError("no required questions")
            return result

        plan = self.step("research-plan", self.topic, make_plan)
        active = provider or (Search(s.cfg) if s.cfg["searchEndpoint"] else None)
        urls = self.topic["urls"].copy()
        limit = s.cfg["maxSources"]
        questions = plan["questions"]
        for r in range(s.cfg["maxSupplementRounds"] + 1):

            def acquire(
                qs: list[Data] = questions, round_no: int = r, urls: list[str] = urls
            ) -> Data:
                errors = []
                if active:
                    for q in qs:
                        if len(urls) >= limit:
                            break
                        try:
                            urls.extend(
                                active.search(
                                    q["queries"][round_no % len(q["queries"])], limit - len(urls)
                                )
                            )
                        except Exception as e:
                            errors.append(type(e).__name__)
                return dict(
                    pages=collect(s, urls, limit),
                    errors=errors,
                    search="enabled" if active else "SEARCH_UNAVAILABLE/manual",
                )

            sources = self.step(
                f"research/{r}-sources", dict(questions=questions, urls=list(urls)), acquire
            )
            pages = sources["pages"]
            urls = [p["url"] for p in pages if p["fetchStatus"] == "SUCCESS"]
            write(self.path / "sources.json", sources)
            clips = excerpts(s, pages)
            data = dict(
                topic=self.topic["title"],
                plan=plan,
                clips={k: v["excerpt"] for k, v in clips.items()},
            )

            def build(payload: Data = data, records: Data = clips) -> Data:
                extracted = (
                    s.ask("P04", payload, Archive) if records else dict(facts=[], missing=[])
                )
                return check(extracted, plan, records)

            report = self.step(f"research/{r}-facts", data, build)
            report["sourceCount"] = len({c["sourceId"] for c in clips.values()})
            report["belowPreferred"] = report["sourceCount"] < s.cfg["minPreferredSources"]
            write(self.path / "facts.json", report)
            if report["passed"]:
                return report
            questions = [q for q in questions if q["questionId"] in report["missing"]]
            if not active or not questions or len(urls) >= limit:
                break
        self.status("NEEDS_RESEARCH", missing=questions)
        return report
