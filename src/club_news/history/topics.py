import re
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter
from rapidfuzz.fuzz import ratio

from .base import Data, Schema, Studio, Text, now, write
from .sources import Search, SearchProvider, allowed, collect


class Topic(Schema):
    title: Text
    category: Text
    summary: str = ""
    angle: str = ""
    entities: list[Text] = Field(default_factory=list)
    keywords: list[Text] = Field(default_factory=list)
    tags: list[Text] = Field(default_factory=list)
    era: str = ""
    date: str = ""
    precision: Literal["YEAR", "DAY", "UNKNOWN", "DECADE", "RANGE"] = "UNKNOWN"
    excerpt: str = ""
    urls: list[Text] = Field(default_factory=list)


class Candidates(Schema):
    topics: list[Topic]


class Rating(Schema):
    scores: Annotated[list[Annotated[int, Field(ge=0, le=100)]], Field(min_length=6, max_length=6)]
    reason: Text
    matches: dict[str, Literal["RELATED", "DISTINCT", "DUPLICATE", "UNCERTAIN"]]


def norm(title: str) -> str:
    return re.sub(r"\W+", "", title.casefold())


def merge(s: Studio, old: Data, new: Data) -> None:
    s.index["events"].append(
        dict(action="merge", at=now(), into=old["topicId"], candidate=new["title"])
    )
    for field in ("sourceIds", "urls", "aliases"):
        old[field] = list(dict.fromkeys(old[field] + new[field]))
    old["aliases"] = list(dict.fromkeys([*old["aliases"], new["title"]]))
    old["origins"].extend(new["origins"])


def add(s: Studio, t: Topic, mode: str = "MANUAL", source: Data | None = None) -> str:
    if not norm(t.title) or t.category not in s.cfg["categories"]:
        raise ValueError("invalid title/category")
    for url in t.urls:
        allowed(url, s.cfg)
    topics = s.index["topics"]
    new: Data = dict(
        **t.model_dump(exclude={"urls"}),
        urls=[source["url"]] if source else t.urls,
        sourceIds=[source["sourceId"]] if source else [],
        aliases=[],
        createdAt=now(),
        discoveryMode=mode,
        origins=[
            dict(
                title=t.title, source=source, excerpt=t.excerpt, log=str(s.log.relative_to(s.root))
            )
        ],
    )
    similar: Data = {}
    for key, x in topics.items():
        if x["status"] == "MERGED":
            continue
        if norm(t.title) in map(norm, [x["title"], *x["aliases"]]):
            merge(s, x, new)
            s.save()
            return str(key)
        if (
            x["category"] == t.category
            or set(t.entities) & set(x["entities"])
            or (t.date and t.date[:4] == x["date"][:4])
            or ratio(norm(t.title), norm(x["title"])) > 40
            or len(topics) < 30
        ):
            similar[key] = [x["title"], x["angle"], x["entities"], x["date"]]
    result = s.ask("P02", dict(topic=t.model_dump(), existing=similar), Rating)
    if result["matches"].keys() != similar.keys():
        raise ValueError("bad comparison IDs")
    score = round(sum(a * b for a, b in zip(s.cfg["weights"], result["scores"], strict=True)) / 100)
    related = []
    uncertain = False
    for key, v in result["matches"].items():
        if v == "DUPLICATE":
            merge(s, topics[key], new)
            s.save()
            return str(key)
        if v != "DISTINCT":
            related.append(key)
        uncertain |= v == "UNCERTAIN"
    tid = f"BS-{len(topics) + 1:06}"
    topics[tid] = dict(
        **new,
        topicId=tid,
        score=score,
        evaluation=result,
        relatedTopicIds=related,
        status="CANDIDATE" if uncertain or score < s.cfg["reserve"] else "READY",
    )
    for key in related:
        topics[key]["relatedTopicIds"].append(tid)
    s.save()
    return tid


def discover(s: Studio, query: str = "", provider: SearchProvider | None = None) -> list[str]:
    mode = "SEARCH_DRIVEN" if query else "FIXED_SOURCE"
    limit = s.cfg["maxResults" if query else "maxEntries"]
    urls: list[str] = []
    if query:
        search = provider or Search(s.cfg)
        templates = s.cfg["queryTemplates"]
        for template in templates:
            term = template.format(seed=query)
            urls.extend(search.search(term, max(1, limit // len(templates))))
    else:
        urls = [u for site in s.cfg["sources"] if site["enabled"] for u in site["entryUrls"]]
    pages = collect(s, urls, limit)
    write(s.log / "sources.json", pages)
    s.index.setdefault("lastFetchAt", {}).update(
        {p["sourceKey"]: p["retrievedAt"] for p in pages if "sourceKey" in p}
    )
    s.save()
    ids: list[str] = []
    for page in pages:
        if page["fetchStatus"] != "SUCCESS" or page["sourceId"] in s.index["seen"]:
            continue
        body = (s.root / page["contentRef"]).read_text(encoding="utf8")
        response = s.ask("P01", dict(categories=s.cfg["categories"], body=body[:16000]), Candidates)
        for t in TypeAdapter(list[Topic]).validate_python(response["topics"]):
            if len(ids) >= s.cfg["maxCandidates"]:
                write(s.log / "topics.json", ids)
                return ids
            if t.urls or not t.excerpt or t.excerpt not in body:
                raise ValueError("untraceable candidate")
            ids.append(add(s, t, mode, page))
        s.index["seen"][page["sourceId"]] = page
        s.save()
    write(s.log / "topics.json", ids)
    if not any(p["fetchStatus"] == "SUCCESS" for p in pages):
        raise ValueError("no available articles, see sources.json")
    return ids
