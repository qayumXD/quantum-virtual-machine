@AGENTS.md

## Claude Code Notes
- **Zero-build frontend:** `web/` is pure HTML, CSS Design Tokens, and ES2022 modules served by FastAPI at `/web/index.html` (no Next.js build step required).
- **Built-in slash commands:** Use `/plan` before multi-file edits (aligns with the Teaching Mode Pre-Flight Checkpoint in [AGENTS.md](AGENTS.md)) and `/compact` when long debugging or benchmarking runs fill context.
- **Subagents & MCP servers:** No custom project subagents or project-local MCP servers are currently configured in this repository. Document them here only when actually installed and configured for this workspace.
