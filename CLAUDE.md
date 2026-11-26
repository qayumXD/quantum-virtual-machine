@AGENTS.md

## Claude Code Notes
- **Hierarchical rules:** [web/CLAUDE.md](web/CLAUDE.md) imports `@AGENTS.md` inside `web/` so Next.js 16–specific instructions only activate when working on the frontend.
- **Built-in slash commands:** Use `/plan` before multi-file edits (aligns with the Teaching Mode Pre-Flight Checkpoint in [AGENTS.md](AGENTS.md)) and `/compact` when long debugging or benchmarking runs fill context.
- **Subagents & MCP servers:** No custom project subagents or project-local MCP servers are currently configured in this repository. Only document subagents (e.g., `ui-reviewer`) or MCP servers (e.g., Chrome DevTools, Playwright) here once they are actually installed and configured for this workspace.
