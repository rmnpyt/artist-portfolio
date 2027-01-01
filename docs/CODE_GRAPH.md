# Local source graph

Database: `.codegraph/index.sqlite3` in the repository on Ramin's computer.
This is a graph-shaped SQLite database (nodes, typed edges and source snapshots), not Neo4j or a vector database. No server, external calls or LLM is required.

Run from D:/azam (standard Python 3, no Django dependency):
- `python scripts/codegraph.py index` — refresh source hashes, text and relationships after each change; removed files disappear.
- `python scripts/codegraph.py stats` — coverage and relationships.
- `python scripts/codegraph.py search "gallery" --limit 15` — relevant source lines.
- `python scripts/codegraph.py neighbors gallery` — route/view/template links.
- `python scripts/codegraph.py neighbors portfolio/views.py` — connected source.
- `python scripts/codegraph.py show portfolio/views.py --limit 40` — bounded source.

Future sessions: first check git status, refresh the graph, query the smallest relevant neighborhoods, and read original lines before editing. The repository remains authoritative. The base commit plus file SHA-256 captures working-tree changes, including uncommitted source. Graph reconstruction parses cached text; unchanged files do not need to be reread in the AI context.

Scope: tracked project files plus new files in known source directories; full UTF-8 text for recognized source types, hashes/metadata for binaries. Exclude .env, local settings, media, database, secrets and runtime output. No production records are indexed. The database is ignored by Git and Docker; the builder and instructions may be committed. Recreate locally if deleted.
Limitations: Python AST and heuristic template/CSS extraction are static, not a complete runtime call graph. Symbol-name references are approximate; dynamic imports, CSS/JS-generated classes, ORM runtime relationships and dynamic routes may be missing. Re-check actual source for implementation. Do not add secrets to tracked files.
