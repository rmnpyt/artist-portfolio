"""Local source graph; no external service, embeddings or repository secrets."""
import argparse
import ast
import hashlib
import re
import sqlite3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / ".codegraph" / "index.sqlite3"
NEW_ROOTS = ("config/", "content/", "portfolio/", "marketing/", "translations/", "templates/", "static/", "locale/", "scripts/", "docs/")
EXCLUDE = {".env", "Pipfile.lock", "settings_local.py"}
NEW_FILES = {"requirements-dev.txt", "docker-compose.local.yml"}
TEXT = {".py", ".html", ".css", ".js", ".md", ".yml", ".yaml", ".txt", ".sh", ".conf", ".po", ".json"}
SPECIAL = {"Dockerfile", ".gitignore", ".dockerignore"}


def candidates():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")
    untracked = subprocess.check_output(["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=ROOT).decode("utf-8").split("\0")
    return sorted((set(tracked) | {p for p in untracked if p.startswith(NEW_ROOTS) or p in NEW_FILES}) - {""})


def connect():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER, source TEXT);
    CREATE TABLE IF NOT EXISTS nodes(id TEXT PRIMARY KEY, kind TEXT, path TEXT, label TEXT, line INTEGER);
    CREATE TABLE IF NOT EXISTS edges(src TEXT, relation TEXT, dst TEXT, PRIMARY KEY(src,relation,dst),
        FOREIGN KEY(src) REFERENCES nodes(id), FOREIGN KEY(dst) REFERENCES nodes(id));
    CREATE INDEX IF NOT EXISTS edge_dst ON edges(dst);
    CREATE INDEX IF NOT EXISTS node_path ON nodes(path);
    CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT);
    """)
    return con


def index(con):
    existing = dict(con.execute("SELECT path,sha256 FROM files"))
    seen = set()
    changed = 0
    for rel in candidates():
        p = ROOT / rel
        if not rel or not p.is_file() or p.is_symlink() or p.name in EXCLUDE or p.name.startswith(".env") or any(part in {"media", "staticfiles", ".codegraph", ".git", ".venv", "backups"} for part in p.relative_to(ROOT).parts):
            continue
        data = p.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        seen.add(rel)
        if existing.get(rel) == digest:
            continue
        source = data.decode("utf-8-sig", errors="replace") if p.suffix in TEXT or p.name in SPECIAL else None
        con.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", (rel, digest, len(data), source))
        changed += 1
    for rel in existing.keys() - seen:
        con.execute("DELETE FROM files WHERE path=?", (rel,))
    # Reconstruct relationships from cached text; unchanged files do not need extraction by an AI.
    files = dict(con.execute("SELECT path, source FROM files"))
    con.execute("DELETE FROM edges")
    con.execute("DELETE FROM nodes")

    def node(id, kind, path, label, line=0):
        con.execute("INSERT OR IGNORE INTO nodes VALUES (?,?,?,?,?)", (id, kind, path, label, line))
        return id

    def edge(src, relation, dst):
        con.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?)", (src, relation, dst))

    for path in files:
        node(path, "file", path, Path(path).name)
    templates = {Path(p).name: p for p in files if p.endswith(".html")}
    routes = {}
    symbols = {}
    trees = {}
    css_classes = {}
    for path, source in files.items():
        if source is None:
            continue
        if path.endswith(".py"):
            try:
                trees[path] = ast.parse(source)
            except SyntaxError:
                continue
            for item in trees[path].body:
                if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    sid = node(f"{path}#{item.name}", type(item).__name__, path, item.name, item.lineno)
                    edge(path, "defines", sid)
                    symbols.setdefault(item.name, []).append(sid)
                    if isinstance(item, ast.ClassDef):
                        for child in item.body:
                            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                                mid = node(f"{sid}.{child.name}", "method", path, child.name, child.lineno)
                                edge(sid, "defines", mid)
                            elif isinstance(child, ast.Assign):
                                for target in child.targets:
                                    if isinstance(target, ast.Name):
                                        mid = node(f"{sid}.{target.id}", "attribute", path, target.id, child.lineno)
                                        edge(sid, "defines", mid)
            if path.endswith("/urls.py"):
                for match in re.finditer(r"""name\s*=\s*['"]([^'"]+)['"]""", source):
                    name = match.group(1)
                    rid = node(f"route:{name}", "route", path, name, source.count("\n", 0, match.start()) + 1)
                    routes[name] = rid
                    edge(path, "declares", rid)
        elif path.endswith(".css"):
            for m in re.finditer(r"\.([a-zA-Z_][\w-]*)", source):
                name = m.group(1)
                if name not in css_classes:
                    cid = node(f"css:{name}", "css-class", path, name, source.count("\n", 0, m.start())+1)
                    css_classes[name] = cid
                    edge(path, "defines", cid)
    for path, tree in trees.items():
        # Django ORM relationship fields are explicit edges, including same-module models.
        if path.endswith("/models.py"):
            for model in (item for item in tree.body if isinstance(item, ast.ClassDef)):
                for field in (item for item in model.body if isinstance(item, ast.Assign)):
                    call = field.value
                    if not isinstance(call, ast.Call) or not call.args:
                        continue
                    if ast.unparse(call.func).split(".")[-1] not in {"ForeignKey", "ManyToManyField", "OneToOneField"}:
                        continue
                    name = ast.unparse(call.args[0]).strip("\'\"").split(".")[-1]
                    for target in field.targets:
                        if isinstance(target, ast.Name):
                            sid = f"{path}#{model.name}.{target.id}"
                            for dst in symbols.get(name, []):
                                edge(sid, "model-relates-to", dst)
        for item in ast.walk(tree):
            if isinstance(item, ast.ImportFrom):
                prefix = (Path(path).parent.as_posix().replace("/", ".") + ".") if item.level else ""
                module = prefix + (item.module or "")
                module = module.rstrip(".")
                for target in [module.replace(".", "/") + ".py", module.replace(".", "/")+"/__init__.py"] + [(module+"."+a.name).replace(".", "/")+".py" for a in item.names]:
                    if target in files:
                        edge(path, "imports", target)
            elif isinstance(item, ast.Import):
                for a in item.names:
                    target = a.name.replace(".", "/")+".py"
                    if target in files:
                        edge(path, "imports", target)
            elif isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load):
                for sid in symbols.get(item.id, []):
                    if not sid.startswith(path+"#"):
                        edge(path, "references-symbol", sid)
            elif isinstance(item, ast.Call):
                callee = ast.unparse(item.func)
                if callee == "render" and len(item.args) > 1 and isinstance(item.args[1], ast.Constant):
                    target = templates.get(item.args[1].value)
                    if target:
                        edge(path, "renders", target)
                if callee == "include" and item.args and isinstance(item.args[0], ast.Constant) and isinstance(item.args[0].value, str):
                    target = item.args[0].value.replace(".", "/")+".py"
                    if target in files:
                        edge(path, "includes", target)
                if callee == "path":
                    name = next((k.value.value for k in item.keywords if k.arg=="name" and isinstance(k.value, ast.Constant)), None)
                    if name in routes and len(item.args)>1:
                        view = ast.unparse(item.args[1]).split(".")[-1]
                        for sid in symbols.get(view, []):
                            edge(routes[name], "dispatches", sid)
    for path, source in files.items():
        if source is None:
            continue
        if path.endswith(".html"):
            for tag, name in re.findall(r"""{%\s*(extends|include|url|static)\s+['"]([^'"]+)['"]""", source):
                dst = routes.get(name) if tag == "url" else ("static/"+name if tag=="static" else templates.get(name))
                if dst and (dst in files or dst in routes.values()):
                    edge(path, tag, dst)
            for attr in re.findall(r'class="([^"]+)"', source):
                for name in attr.split():
                    if name in css_classes:
                        edge(path, "uses-css", css_classes[name])
        if path.endswith(".yml") or path.endswith(".sh") or path == "Dockerfile":
            for target in files:
                if target != path and (target in source or (Path(target).name in {"Dockerfile","requirements.txt","manage.py","nginx.conf"} and Path(target).name in source)):
                    edge(path, "mentions-file", target)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    con.execute("INSERT OR REPLACE INTO metadata VALUES ('base_commit',?)", (commit,))
    con.commit()
    print(f"Indexed {len(seen)} files; {changed} new/changed, {len(existing.keys()-seen)} removed.")
    stats(con)


def stats(con):
    print("Base commit:", con.execute("SELECT value FROM metadata WHERE key='base_commit'").fetchone())
    print("Files, text files:", con.execute("SELECT count(*),count(source) FROM files").fetchone())
    print("Nodes:", con.execute("SELECT count(*) FROM nodes").fetchone()[0])
    print("Edges:", con.execute("SELECT count(*) FROM edges").fetchone()[0])
    for row in con.execute("SELECT relation,count(*) FROM edges GROUP BY relation ORDER BY relation"):
        print(*row)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("index")
    sub.add_parser("stats")
    for cmd in ("search", "neighbors", "show"):
        a = sub.add_parser(cmd)
        a.add_argument("term")
        a.add_argument("--limit", type=int, default=30)
    args = p.parse_args()
    with connect() as con:
        if args.action == "index":
            index(con)
        elif args.action == "stats":
            stats(con)
        elif args.action == "search":
            for path, source in con.execute("SELECT path,source FROM files WHERE instr(lower(source),lower(?))>0 ORDER BY path", (args.term,)):
                for num, line in enumerate(source.splitlines(), 1):
                    if args.term.casefold() in line.casefold() and args.limit > 0:
                        print(f"{path}:{num}: {line[:250]}")
                        args.limit -= 1
                if args.limit <= 0:
                    break
        elif args.action == "neighbors":
            for row in con.execute("""SELECT e.src,e.relation,e.dst FROM edges e
                JOIN nodes a ON a.id=e.src JOIN nodes b ON b.id=e.dst
                WHERE a.id=? OR b.id=? OR a.label=? OR b.label=?
                ORDER BY e.src,e.relation,e.dst LIMIT ?""", (args.term, args.term, args.term, args.term,args.limit)):
                print(" -> ".join(row))
        elif args.action == "show":
            row = con.execute("SELECT source FROM files WHERE path=?", (args.term,)).fetchone()
            if row is None or row[0] is None:
                p.error("No indexed source")
            for num, line in enumerate(row[0].splitlines(), 1):
                if num > args.limit:
                    break
                print(f"{num}: {line}")


if __name__ == "__main__":
    main()
