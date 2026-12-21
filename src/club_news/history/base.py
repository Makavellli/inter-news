from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import httpx
import yaml
from openai import APIError, OpenAI
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from club_news.config.loader import load_config
from club_news.sources.http import utcnow

type Data = dict[str, Any]
type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def now() -> str:
    return utcnow().isoformat()


def digest(x: Any) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf8"))


def write(p: Path, x: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(uuid4().hex + ".tmp")
    tmp.write_text(
        x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, indent=2),
        encoding="utf8",
        newline="\n",
    )
    tmp.replace(p)


@contextmanager
def locked(root: Path) -> Iterator[None]:
    """Kernel releases the local advisory lock even on a hard process exit."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a+b") as f:
        if sys.platform == "win32":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            for attempt in range(101):
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if attempt == 100:
                        raise
                    time.sleep(0.1)
        yield


class Studio:
    def __init__(
        self,
        config: Path = Path("config"),
        model: Callable[[str, Data], str] | None = None,
        root: Path | None = None,
    ):
        bundle = load_config(config)
        self.cfg: Data = yaml.safe_load((config / "history.yaml").read_text(encoding="utf8"))
        if self.cfg["schema_version"] != 1 or sum(self.cfg["weights"]) != 100:
            raise ValueError("invalid history schema or weights")
        for key in (
            "maxEntries",
            "maxCandidates",
            "maxSources",
            "maxResults",
            "maxTechnicalAttempts",
        ):
            if not isinstance(self.cfg[key], int) or self.cfg[key] < 1:
                raise ValueError(f"invalid {key}")
        for key in ("maxSupplementRounds", "maxRepairRounds"):
            if not isinstance(self.cfg[key], int) or self.cfg[key] < 0:
                raise ValueError(f"invalid {key}")
        self.ai = bundle.ai.openai_compat if bundle.ai.provider == "openai_compat" else None
        self.model = model
        self.root = (root or Path(bundle.app.paths.outputs)) / "stories"
        self.catalog = self.root / "catalog.json"
        self.index: Data = (
            read(self.catalog)
            if self.catalog.exists()
            else dict(topics={}, tasks={}, issue=0, seen={}, events=[])
        )
        self.log = self.root / "discovery" / uuid4().hex
        self.fetches = 0

    def save(self) -> None:
        write(self.catalog, self.index)

    def ask[T: Schema](self, key: str, data: Data, schema: type[T]) -> Data:
        prompt = self.cfg["system"] + "\n" + self.cfg["prompts"][key]
        ai = self.ai
        feedback = ""
        repaired = False
        for i in range(self.cfg["maxTechnicalAttempts"]):
            path = self.log / "calls" / f"{time.time_ns()}-{uuid4().hex}-{key}.json"
            record: Data = dict(
                prompt=key,
                version=self.cfg["version"],
                system=prompt + feedback,
                input=data,
                attempt=i + 1,
                startedAt=now(),
            )
            try:
                if self.model:
                    raw = self.model(key, data)
                    record["model"] = "fixture"
                else:
                    if not ai or not os.getenv(ai.api_key_env):
                        raise RuntimeError("OpenAI compatible model or key missing")
                    record["model"] = ai.model
                    with OpenAI(
                        api_key=os.environ[ai.api_key_env],
                        base_url=ai.base_url,
                        timeout=ai.timeout_seconds,
                        max_retries=0,
                        http_client=httpx.Client(follow_redirects=False),
                    ) as client:
                        result = client.chat.completions.create(
                            model=ai.model,
                            messages=[
                                {"role": "system", "content": prompt + feedback},
                                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
                            ],
                            response_format={"type": "json_object"},
                            temperature=ai.temperature,
                            max_tokens=ai.max_tokens,
                        )
                    record.update(response=result.model_dump(mode="json"), model=result.model)
                    if not result.choices or result.choices[0].finish_reason != "stop":
                        raise ValueError("incomplete response")
                    raw = result.choices[0].message.content or ""
                record["raw"] = raw
                return schema.model_validate_json(raw).model_dump()
            except ValidationError as error:
                record["error"] = str(error)
                if repaired or i + 1 >= self.cfg["maxTechnicalAttempts"]:
                    raise
                repaired = True
                feedback = (
                    "\n上次结构错误,请纠正并完整重答:"
                    + str(error.errors(include_input=False))[:1500]
                )
            except APIError as error:
                record["error"] = (
                    f"{type(error).__name__} HTTP {getattr(error, 'status_code', None)}"
                )
                if i + 1 >= self.cfg["maxTechnicalAttempts"] or getattr(
                    error, "status_code", None
                ) in (400, 401, 403):
                    raise RuntimeError(record["error"]) from None
                time.sleep(2**i)
            finally:
                write(path, {**record, "finishedAt": now()})
        raise ValueError("invalid attempts")
