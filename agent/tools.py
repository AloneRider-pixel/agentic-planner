"""Tools the agent can call. Each tool returns a plain string or raises ToolError."""
import ast
import operator
import re
from pathlib import Path

import requests

WIKI_API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "agentic-planner/1.0 (take-home assignment; contact bihimanshu21@gmail.com)"}


class ToolError(RuntimeError):
    pass


_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.FloorDiv: operator.floordiv,
}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ToolError("unsupported expression; use numbers and + - * / ** % only")


def calculator(expression: str) -> str:
    """Safely evaluate an arithmetic expression, e.g. '(1200 - 900) / 900 * 100'."""
    expression = str(expression).replace(",", "").strip()
    if not expression:
        raise ToolError("empty expression")
    try:
        return str(round(_eval(ast.parse(expression, mode="eval").body), 6))
    except ZeroDivisionError:
        raise ToolError("division by zero")
    except SyntaxError:
        raise ToolError(f"could not parse '{expression}' as arithmetic")


def wiki_search(query: str, limit: int = 5) -> str:
    """Search Wikipedia and return matching page titles with a snippet."""
    r = requests.get(WIKI_API, headers=UA, timeout=15, params={
        "action": "query", "list": "search", "srsearch": query, "srlimit": int(limit), "format": "json"})
    r.raise_for_status()
    hits = r.json().get("query", {}).get("search", [])
    if not hits:
        raise ToolError(f"no results for '{query}'; try different keywords")
    clean = lambda s: re.sub(r"<[^>]+>", "", s)
    return "\n".join(f"- {h['title']}: {clean(h['snippet'])}" for h in hits)


def wiki_page(title: str, max_chars: int = 3000) -> str:
    """Fetch the plain-text intro and key facts of a Wikipedia page by exact title."""
    r = requests.get(WIKI_API, headers=UA, timeout=15, params={
        "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
        "titles": title, "format": "json"})
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    text = page.get("extract")
    if not text:
        raise ToolError(f"page '{title}' not found; use wiki_search to get an exact title")
    return text[: int(max_chars)]


WIKIDATA_API = "https://www.wikidata.org/w/api.php"
_PROPS = {"P1082": "population", "P2046": "area_km2", "P2044": "elevation_m", "P571": "inception",
          "P1128": "employees", "P2139": "revenue"}


def wikidata_facts(title: str) -> str:
    """Get structured facts (population with year, area, elevation, inception) for a Wikipedia page title from Wikidata."""
    r = requests.get(WIKI_API, headers=UA, timeout=15, params={
        "action": "query", "prop": "pageprops", "ppprop": "wikibase_item", "redirects": 1,
        "titles": title, "format": "json"})
    r.raise_for_status()
    page = next(iter(r.json().get("query", {}).get("pages", {}).values()), {})
    qid = page.get("pageprops", {}).get("wikibase_item")
    if not qid:
        raise ToolError(f"no Wikidata item for '{title}'; use wiki_search to get an exact title")
    r = requests.get(WIKIDATA_API, headers=UA, timeout=15, params={
        "action": "wbgetentities", "ids": qid, "props": "claims", "format": "json"})
    r.raise_for_status()
    claims = r.json()["entities"][qid].get("claims", {})
    lines = [f"Wikidata item {qid} for '{title}'"]
    for pid, label in _PROPS.items():
        for c in claims.get(pid, [])[-4:]:
            snak = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if snak is None:
                continue
            val = snak.get("amount") or snak.get("time") or str(snak)
            when = ""
            for q in c.get("qualifiers", {}).get("P585", []):
                when = " (as of " + str(q.get("datavalue", {}).get("value", {}).get("time", "?"))[1:11] + ")"
            lines.append(f"- {label}: {val}{when}")
    if len(lines) == 1:
        raise ToolError(f"Wikidata has none of the known properties for '{title}'")
    return "\n".join(lines)


def read_file(path: str) -> str:
    """Read a UTF-8 text file from the working directory (max 4000 chars)."""
    p = Path(path)
    if p.is_absolute() or ".." in p.parts:
        raise ToolError("only relative paths inside the working directory are allowed")
    if not p.is_file():
        raise ToolError(f"file '{path}' does not exist")
    return p.read_text(encoding="utf-8", errors="replace")[:4000]


TOOLS = {
    "calculator": (calculator, {"expression": "arithmetic expression string"}),
    "wiki_search": (wiki_search, {"query": "search keywords", "limit": "optional int, default 5"}),
    "wiki_page": (wiki_page, {"title": "exact Wikipedia page title", "max_chars": "optional int"}),
    "wikidata_facts": (wikidata_facts, {"title": "exact Wikipedia page title"}),
    "read_file": (read_file, {"path": "relative file path"}),
}


def describe_tools():
    return "\n".join(f"- {name}({', '.join(f'{k}: {v}' for k, v in spec.items())}): {fn.__doc__}"
                     for name, (fn, spec) in TOOLS.items())
