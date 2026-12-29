# Gait by Piercroft

Make every session count.

Gait is a private, local health check for your AI coding habits. It reads the Claude Code
session files already on your computer and tells you, in one screen, up to three habits worth
changing. Later you can run it again and see whether they changed.

**Status: V1 pre-release.** Not yet published.

## What it does, and why

If you keep running into usage limits, a token counter tells you how much you used but not what
to do about it. Gait looks for patterns in how sessions went: very large context carried on each
request, the same file read again and again, the same failing command repeated, very large tool
output, and subagents doing each other's work.

It is for people who use Claude Code often and want practical advice without learning how
context windows and caching work.

Other tools cover parts of this, including Claude Code's own `/usage` and `/insights`
([comparison](docs/COMPETITIVE_ANALYSIS.md)). Gait's focus is narrow: at most three changes, a
before/after check, output you can safely share, no model calls, and one file you can read.

## Run it

You need Python 3.11 or newer. There is nothing to install.

```
python gait.py --demo        # made-up data, reads nothing
python gait.py               # your last 7 days
python gait.py --days 14
python gait.py --compare     # last 7 days against the 7 before
python gait.py --periods 2026-11-01:2026-11-07 2026-11-15:2026-11-21
python gait.py --config-dir /path/to/claude-config
```

On some systems the command is `python3`. Gait looks in `--config-dir`, then
`CLAUDE_CONFIG_DIR`, then `~/.claude` and `~/.config/claude`.

**Read it first.** All of the code is in [gait.py](gait.py), standard library only.

## Example (made-up data)

```
GAIT BY PIERCROFT
Make every session count.

Analysis period: Last 7 days
Data coverage: Sufficient

ACTIVITY
Sessions analyzed                          3
Recorded model requests                  120
Recorded tool calls                      120

YOUR RECOMMENDATIONS

1. Reduce large tool responses (moderate signal)
   Evidence: 6 tool responses were over 20K characters (5 per 100).
   Try: Ask for filtered or summarised command output, and read only the
   part of a file you need.
```

(Trimmed. Run `--demo` for the full report.)

## Comparing periods

`--compare` applies the same rules to two periods and shows rates side by side, with sample
counts. It warns when the amount of work differs a lot. The changes are observations: easier
work also means fewer failures. Claude Code deletes session files after 30 days by default
(`cleanupPeriodDays` setting), so you can only compare what is still there. Gait saves nothing.

## Privacy

Gait reads `*.jsonl` files under your Claude Code `projects` folder. It makes no network
connections, starts no other programs, writes no files and follows no links out of that folder.
The report contains fixed text and numbers only. These points are covered by tests; see
[the privacy model](docs/PRIVACY_MODEL.md) for what those tests do and do not prove.

## Limits

- The thresholds are starting guesses, not validated figures
  ([methodology](docs/DIAGNOSTIC_METHODOLOGY.md)).
- Claude Code's file format is internal and can change in any release.
- Output tokens can be undercounted, especially for subagents.
- Recorded tokens are not the same as billed tokens or subscription limit use.
- Gait cannot tell whether a long session or a repeated step was justified.
- It does not assess instruction files or tool definitions.

## Platforms

Automated tests run on Windows, Linux and macOS with Python 3.11 and 3.14 (GitHub Actions).
WSL (Ubuntu) passes the tests. It has been run on real session history on Windows only.

## Development

```
python -m unittest discover -s tests
```

Bugs and contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Security and privacy problems:
[SECURITY.md](SECURITY.md). **Never post a real transcript in an issue.**

## License

[MIT](LICENSE). Gait is an independent tool by Piercroft. It is not affiliated with or endorsed
by Anthropic.
