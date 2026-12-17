"""Generate documentation/CODEBASE_MAP.md: a navigable map of the PartGram app for agents and people.

Standard library only (ast + re), no model call, no network. Covers:
  - app/*.py      module purpose, size, internal imports / imported-by, FastAPI routes, classes, functions
  - app/static/*  frontend functions (app.js) grouped by its section banners, HTML entry points
  - scripts/*.py  CLI purpose and functions
  - tests/*.py    what each test file covers (app modules imported, test count)

Line numbers point at definitions (`app/main.py:612`). Regenerate after code changes:

    .venv/bin/python scripts/codemap.py            # write the map
    .venv/bin/python scripts/codemap.py --check    # exit 1 if the map is out of date (CI / pre-commit)
"""

import argparse
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "documentation" / "CODEBASE_MAP.md"
HTTP = {"get", "post", "put", "delete", "patch", "api_route"}

# Pipeline order from CLAUDE.md, so the reader sees the stages in the order data flows.
PIPELINE = ["ingest", "fetch", "media", "vision", "flatten", "prompts", "prompt_versions", "scoring", "llm",
            "guard", "pipeline", "jobs", "runs", "iterations", "recap", "genmedia", "evaluate", "export"]


def rel(p):
    return p.relative_to(ROOT).as_posix()


def first_line(doc):
    if not doc:
        return ""
    line = doc.strip().splitlines()[0].strip()
    return line if len(line) <= 140 else line[:137] + "..."


def signature(fn):
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        names.append("*")
    names += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    return ", ".join(n for n in names if n not in ("self", "cls"))


def routes_of(fn):
    """FastAPI decorators like @app.get("/api/x") or @app.api_route("/x", methods=[...])."""
    out = []
    for d in fn.decorator_list:
        if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in HTTP):
            continue
        path = d.args[0].value if d.args and isinstance(d.args[0], ast.Constant) else "?"
        if d.func.attr == "api_route":
            methods = next((ast.literal_eval(k.value) for k in d.keywords if k.arg == "methods"), ["GET"])
        else:
            methods = [d.func.attr.upper()]
        out.append(("/".join(methods), path))
    return out


def deps_of(fn):
    """Auth dependencies in the signature: Depends(auth.require_admin) -> 'require_admin'."""
    found = set()
    for node in ast.walk(fn.args):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Depends" and node.args:
            arg = node.args[0]
            found.add(arg.attr if isinstance(arg, ast.Attribute) else getattr(arg, "id", "?"))
    return sorted(found)


def parse_py(path, package):
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    info = {"path": rel(path), "lines": src.count("\n") + 1, "doc": first_line(ast.get_docstring(tree)),
            "imports": set(), "routes": [], "classes": [], "functions": [], "tests": 0}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level and package:                       # from . import x / from .x import y
                if node.module:
                    info["imports"].add(node.module.split(".")[0])
                else:
                    info["imports"].update(a.name for a in node.names)
            elif node.module and node.module.split(".")[0] in ("app", "scripts"):
                parts = node.module.split(".")
                if len(parts) > 1:
                    info["imports"].add(parts[1])
                else:
                    info["imports"].update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                parts = a.name.split(".")
                if parts[0] == "app" and len(parts) > 1:
                    info["imports"].add(parts[1])
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            r = routes_of(node)
            if node.name.startswith("test_"):
                info["tests"] += 1
            elif r:
                info["routes"].append({"routes": r, "name": node.name, "line": node.lineno, "deps": deps_of(node),
                                       "doc": first_line(ast.get_docstring(node))})
            else:
                info["functions"].append({"name": node.name, "line": node.lineno, "sig": signature(node),
                                          "doc": first_line(ast.get_docstring(node))})
        elif isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) for b in node.bases]
            methods = [m.name for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
            info["tests"] += sum(m.startswith("test_") for m in methods)
            info["classes"].append({"name": node.name, "line": node.lineno, "bases": bases, "methods": methods,
                                    "doc": first_line(ast.get_docstring(node))})
    return info


JS_FUNC = re.compile(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(|^const\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")
JS_SECTION = re.compile(r"^//\s*-{4,}\s*(.+?)\s*$")
JS_API = re.compile(r"""api\(\s*[`"'](/api/[^`"'?$]*)""")


def parse_js(path):
    sections, current = [], {"title": "(top)", "line": 1, "funcs": []}
    apis = defaultdict(set)
    lines = path.read_text(encoding="utf-8").splitlines()
    fn = None
    for i, line in enumerate(lines, 1):
        m = JS_SECTION.match(line)
        if m:
            if current["funcs"]:
                sections.append(current)
            current = {"title": m.group(1), "line": i, "funcs": []}
            continue
        m = JS_FUNC.match(line)
        if m:
            fn = m.group(1) or m.group(2)
            current["funcs"].append((fn, i))
        for a in JS_API.findall(line):
            apis[a.rstrip("/")].add(fn or "(top)")
    if current["funcs"]:
        sections.append(current)
    return {"path": rel(path), "lines": len(lines), "sections": sections, "apis": apis}


def fmt_fn(f, path):
    doc = f" — {f['doc']}" if f["doc"] else ""
    return f"- `{f['name']}({f['sig']})` `{path}:{f['line']}`{doc}"


def render():
    app = {p.stem: parse_py(p, True) for p in sorted((ROOT / "app").glob("*.py")) if p.stem != "__init__"}
    scripts = [parse_py(p, False) for p in sorted((ROOT / "scripts").glob("*.py"))]
    tests = [parse_py(p, False) for p in sorted((ROOT / "tests").glob("*.py")) if p.stem != "__init__"]
    js = [parse_js(p) for p in sorted((ROOT / "app" / "static").glob("*.js"))]
    html = sorted(rel(p) for p in (ROOT / "app" / "static").glob("*.html"))

    imported_by = defaultdict(set)
    for name, m in app.items():
        for d in m["imports"]:
            if d in app:
                imported_by[d].add(name)
    tested_by = defaultdict(list)
    for t in tests:
        for d in t["imports"]:
            if d in app:
                tested_by[d].append(Path(t["path"]).name)

    order = [n for n in PIPELINE if n in app] + sorted(n for n in app if n not in PIPELINE)
    out = ["# PartGram codebase map", "",
           "> Generated by `scripts/codemap.py` — do not edit by hand. Regenerate with",
           "> `.venv/bin/python scripts/codemap.py` (check freshness with `--check`).",
           "> Rules, invariants and commands live in `CLAUDE.md`; this file is *where things are*.", "",
           "## How to use this map", "",
           "- Find the module by its one-line purpose below, then jump to `path:line`.",
           "- HTTP endpoint → handler: see **API routes** (method, path, handler, auth dependency).",
           "- Change impact: each module lists who imports it (`imported by`) and which test files import it.",
           "- UI behaviour: see **Frontend**; each function is listed under the `// ----` section banner it sits in,",
           "  and **UI → API** shows which frontend functions call which endpoint.", "",
           "## Layout", "",
           "| Path | What |", "| :--- | :--- |",
           "| `app/` | FastAPI app + pipeline (Python) |",
           "| `app/static/` | Single-page UI (`index.html`, `app.js`, `style.css`) and blind review page |",
           "| `scripts/` | CLIs: scoring, collection tests, prompt evidence, backlog/sprint tooling |",
           "| `tests/` | Offline pytest suite (fake LLM clients, no network) |",
           "| `uploads/` | Runtime state: one folder per session, `_prompts/library.json`, `_collections/` (gitignored) |",
           "| `data/` | `users.json` (accounts), sample data |",
           "| `backlog/`, `sprints/` | Ticket backlog and sprint plans (`scripts/backlog.py`, `scripts/sprint.py`) |",
           "| `old/` | Legacy subprojects (FirstTest-prompts, bias study, instagram downloader, data-template) |",
           "", "## Pipeline modules (data-flow order)", ""]
    out.append("| Module | Lines | Purpose | Imports (app) | Imported by |")
    out.append("| :--- | ---: | :--- | :--- | :--- |")
    for n in order:
        m = app[n]
        imps = ", ".join(sorted(d for d in m["imports"] if d in app)) or "—"
        by = ", ".join(sorted(imported_by[n])) or "—"
        out.append(f"| [`app/{n}.py`](#app{n}py) | {m['lines']} | {m['doc'] or '—'} | {imps} | {by} |")

    out += ["", "## API routes", "", "| Method | Path | Handler | Auth | Purpose |", "| :--- | :--- | :--- | :--- | :--- |"]
    for n in order:
        for r in app[n]["routes"]:
            for method, path in r["routes"]:
                auth = ", ".join(r["deps"]) or "none"
                out.append(f"| {method} | `{path}` | `{r['name']}` `app/{n}.py:{r['line']}` | {auth} | {r['doc']} |")

    out += ["", "## Modules in detail", ""]
    for n in order:
        m = app[n]
        out += [f"### app/{n}.py", "", f"{m['doc'] or '(no module docstring)'} — {m['lines']} lines.", ""]
        if tested_by[n]:
            out += [f"Tested by: {', '.join(sorted(set(tested_by[n])))}", ""]
        for c in m["classes"]:
            bases = f"({', '.join(c['bases'])})" if c["bases"] else ""
            meth = f" methods: {', '.join(c['methods'])}" if c["methods"] else ""
            doc = f" — {c['doc']}" if c["doc"] else ""
            out.append(f"- class `{c['name']}{bases}` `app/{n}.py:{c['line']}`{doc}{meth}")
        for f in m["functions"]:
            out.append(fmt_fn(f, f"app/{n}.py"))
        if m["routes"]:
            out.append(f"- {len(m['routes'])} route handlers (see API routes)")
        out.append("")

    out += ["## Frontend", ""]
    out += [f"- Entry pages: {', '.join(f'`{h}`' for h in html)}", ""]
    for j in js:
        out += [f"### {j['path']} ({j['lines']} lines)", ""]
        for s in j["sections"]:
            funcs = ", ".join(f"`{f}`:{ln}" for f, ln in s["funcs"])
            out.append(f"- **{s['title']}** (`{j['path']}:{s['line']}`): {funcs}")
        out += ["", "#### UI → API", "", "| Endpoint | Called from |", "| :--- | :--- |"]
        for a in sorted(j["apis"]):
            out.append(f"| `{a}` | {', '.join(f'`{x}`' for x in sorted(j['apis'][a]))} |")
        out.append("")

    out += ["## Scripts", "", "| Script | Purpose | Uses (app) |", "| :--- | :--- | :--- |"]
    for s in scripts:
        imps = ", ".join(sorted(d for d in s["imports"] if d in app)) or "—"
        out.append(f"| `{s['path']}` | {s['doc'] or '—'} | {imps} |")

    out += ["", "## Tests", "", "| File | Tests | Purpose | App modules imported |", "| :--- | ---: | :--- | :--- |"]
    for t in tests:
        imps = ", ".join(sorted(d for d in t["imports"] if d in app)) or "—"
        out.append(f"| `{t['path']}` | {t['tests']} | {t['doc'] or '—'} | {imps} |")
    out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the map on disk is out of date")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    text = render()
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if current != text:
            print(f"{rel(args.out) if args.out.is_relative_to(ROOT) else args.out} is out of date; "
                  f"run: .venv/bin/python scripts/codemap.py", file=sys.stderr)
            return 1
        print("codebase map is up to date")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out} ({text.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
