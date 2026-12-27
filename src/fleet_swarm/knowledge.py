"""Manual retrieval (BM25) and read-only fleet lookups."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from importlib.resources import files

from pydantic import BaseModel

DATA = files("fleet_swarm") / "data"


class Section(BaseModel):
    id: str
    title: str
    fault: str
    part: str | None
    body: str


@lru_cache
def sections() -> dict[str, Section]:
    out = {}
    pattern = r"^## (\S+) ([^\n]+)\nFault: (\S+)\nPart: (\S+)\n(.+?)(?=\n## |\Z)"
    for m in re.finditer(pattern, (DATA / "manual.md").read_text(), re.M | re.S):
        id_, title, fault, part, body = m.groups()
        out[id_] = Section(id=id_, title=title, fault=fault, part=None if part == "none" else part, body=body.strip())
    return out


@lru_cache
def fleet() -> dict:
    return json.loads((DATA / "fleet.json").read_text())


_STOP = set("a an and the of in to is it or with from do not be by on as at for while until this that".split())


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


@lru_cache
def _index():
    docs = {s.id: Counter(_tokens(f"{s.title} {s.title} {s.body}")) for s in sections().values()}
    df = Counter(w for d in docs.values() for w in d)
    avg = sum(sum(d.values()) for d in docs.values()) / len(docs)
    return docs, df, avg


def search(query: str, k: int = 4) -> list[Section]:
    docs, df, avg = _index()
    n = len(docs)

    def score(d: Counter) -> float:
        size = sum(d.values())
        return sum(
            math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) * d[w] * 2.5 / (d[w] + 1.5 * (0.25 + 0.75 * size / avg))
            for w in set(_tokens(query))
            if w in d
        )

    ranked = sorted(((score(d), i) for i, d in docs.items()), reverse=True)
    return [sections()[i] for s, i in ranked[:k] if s > 0]


def pick_depot(vehicle_id: str) -> str | None:
    """Nearest depot with a free bay."""
    f = fleet()
    km = f["vehicles"][vehicle_id]["depot_km"]
    return next((d for d in sorted(km, key=km.get) if f["depots"][d]["free_bays"] > 0 or km[d] == 0), None)
