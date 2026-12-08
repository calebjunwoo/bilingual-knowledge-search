# GEMINI.md

All project rules for agents live in AGENTS.md; this file imports it so Gemini follows
the same rules as Codex, Orca and Claude Code.

@AGENTS.md

## Gemini specifics

- Typical roles here: second review of a diff, or a read-only research question. Review
  the code in this repository only; do not send fixtures, database rows or `.env` content
  anywhere.
- If you change code, the same worktree, isolation and done rules apply (AGENTS.md §3–§6).
