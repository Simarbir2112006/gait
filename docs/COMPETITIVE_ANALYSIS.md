# Competitive analysis

Checked 2026-12-30 from official docs, READMEs and package listings. Nothing was installed or
run, so claims about other tools are as their authors state them. "n/s" = not stated.

## Built into Claude Code

| Command | What it does | Gap |
|---|---|---|
| [`/usage`](https://code.claude.com/docs/en/costs) | Tokens, cost, plan limits; on paid plans, attribution and behaviour recommendations (24h or 7d), some it can act on | Closest built-in overlap. No period comparison or share export documented |
| [`/context`](https://code.claude.com/docs/en/commands) | Current context grid with suggestions | No history |
| [`/insights`](https://code.claude.com/docs/en/costs) | HTML report on friction and suggestions | Uses model calls and tokens |
| [`/doctor`, alias `/checkup`](https://code.claude.com/docs/en/commands) | Setup and CLAUDE.md diagnosis | Not a habits report |

## Named competitors

| Tool | Capabilities and method | Install, platforms, privacy, output | Overlap / limits |
|---|---|---|---|
| [ccusage](https://ccusage.com/) | Token and cost reporting across about 20 agent CLIs; estimates from price lists | npm; local; terminal, JSON | Low. No behavioural coaching found |
| [UsageCut](https://github.com/NeoZi12/usagecut-cli) (MIT) | Waste scan, repeat reads, idle MCP servers, fixes, live trimmer | npx; **uploads aggregates by default** (`--json` does not); web report | Grades and rankings; trimming focus |
| [ctxprof](https://pypi.org/project/ctxprof/) (MIT) | Context/cache profiler, dashboard, ranked avoidable cost, cross-session compare, risk scan | Python 3.9+, no deps; local, read-only; TUI | Medium-high. Broader and more technical; token estimates |
| [Tokentamer](https://github.com/keithmackay/tokentamer) (MIT) | 12 waste categories; a model judges, with quotes | Node 18+; Markdown; privacy n/s | Spends tokens; one project at a time |
| [GAUNTLET](https://github.com/kdoble/claude-gauntlet) (MIT) | 8 heuristics on one skill or agent; before/after baseline; redacted share | stdlib Python 3.9+, no network; HTML, JSON | High technical overlap; scope is one skill/agent, not habits |
| [Usage Advisor](https://github.com/LZong-tw/claude-code-usage-advisor) (MIT) | Compares settings with actual use | Node 18+; local; JSON may include project paths | Configuration advice; no comparison |

## Other close tools

| Tool | Summary |
|---|---|
| [claude-doctor](https://github.com/millionco/claude-doctor) | Behaviour detectors (edit thrashing, error loops). Closest on behaviour |
| [Tokenomics](https://github.com/galando/tokenomics) | 10 detectors, coaching, auto-fix. Closest on coaching |
| [Claude Insight](https://github.com/arodriguezcb/claude-insights) | Stdlib Python fluency score; analysis uses Claude |
| [Token-Efficiency Coach](https://github.com/Jimmynycu/token-efficiency) | 8 detectors, end-of-session coaching |
| [claude-usage-analyzer](https://github.com/SingggggYee/claude-usage-analyzer) | Rust token-sink finder |

Not examined: claude-crusts, token-coach, tokenscope, claude-session-analyzer. The list is not
exhaustive.

## Name collision

"Gait" is in use: PyPI [`gait`](https://pypi.org/project/gait/) and
[`gait-ai`](https://pypi.org/project/gait-ai/) (installs a `gait` command), plus several
AI developer tools on GitHub. Product name stays "Gait by Piercroft". If published to PyPI, use
`gait-checkup` (unregistered on the check date). Trademarks were not checked.

## Verdict

No tool found duplicates the whole combination, but each piece exists somewhere. "Local",
"no network" and "gives recommendations" are not differentiators on their own. The gap is the
workflow: **at most three habit changes, then a check on whether they changed, safe to share**.
It is narrow, and a `/usage` update could close it.

Positioning: *Three habits to change, and a check on whether you did. Offline, no model calls,
safe to share.*

Claude Code deletes session data after 30 days by default (`cleanupPeriodDays`), which limits
how far back a comparison can reach.
