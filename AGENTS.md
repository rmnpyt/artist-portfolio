# Agent Instructions

## Planning Workflow

When the user puts the assistant in plan mode and asks for a plan:

- Create a development plan for the requested work.
- Ask clarifying questions to understand the exact requirement before implementation.
- Do not implement code or create final project files while still in plan mode.
- Wait for the user to switch to build mode before making file changes.
- In build mode, implement the agreed plan and document it in Markdown when requested.

## User Preference

The user expects plan mode to be used for discovery, planning, and questions. Implementation should happen only after the user confirms or switches to build mode.

## Persistent source graph

Before future code changes, read `docs/CODE_GRAPH.md`, refresh the local index with `python scripts/codegraph.py index`, and query the relevant graph neighbors/search results instead of rereading the whole repository. Verify the actual source lines before editing. Refresh after code changes. The graph database is local and ignored by Git/Docker; do not add secrets, personal records, or runtime data to it.
