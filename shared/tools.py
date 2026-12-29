"""Bounded lexical lookup over a single bundled, read-only Markdown resource."""

import json
import re
import unicodedata
from pathlib import Path

_MAX_QUERY = 80
TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_knowledge",
        "description": "按主题词查询瓦力语音原型的本地说明。无相关资料时返回空列表。",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1, "maxLength": _MAX_QUERY}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def _load():
    source = Path(__file__).parent / "knowledge" / "walle.md"
    for section in source.read_text(encoding="utf-8").split("\n## ")[1:]:
        heading, keywords, body = section.strip().split("\n", 2)
        identifier, title = heading.split(" | ")
        terms = tuple(keywords.removeprefix("关键词：").casefold().split())
        yield identifier, title, terms, body[:180]


_ENTRIES = tuple(_load())


def _query(value):
    if not isinstance(value, str) or len(value) > _MAX_QUERY or not value.isprintable():
        raise ValueError("invalid knowledge query")
    query = unicodedata.normalize("NFKC", value).strip()
    if (
        not query
        or len(query) > _MAX_QUERY
        or query.startswith((".", "~"))
        or re.search(r"[/\\]|\.\.|\b(?:file|https?):|\.[a-zA-Z0-9]{1,8}\b", query, re.I)
    ):
        raise ValueError("expected a topic, not a path")
    return value.strip()


def _one_field(pairs):
    if len(pairs) != 1 or pairs[0][0] != "query":
        raise ValueError("expected only query")
    return dict(pairs)


def validate_call(name: str, arguments: str) -> str:
    if name != "lookup_knowledge" or not isinstance(arguments, str) or len(arguments) > 1024:
        raise ValueError("invalid tool request")
    try:
        args = json.loads(arguments, object_pairs_hook=_one_field)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("invalid tool arguments") from None
    if not isinstance(args, dict):
        raise ValueError("expected object")
    return _query(args["query"])


def lookup_knowledge(query: str) -> list[dict]:
    topic = unicodedata.normalize("NFKC", _query(query)).casefold()
    hits = []
    for identifier, title, terms, snippet in _ENTRIES:
        score = sum(term in topic for term in terms)
        if score:
            hits.append((score, dict(id=identifier, title=title, snippet=snippet)))
    hits.sort(key=lambda hit: hit[0], reverse=True)
    return [item for _, item in hits[:3]]
