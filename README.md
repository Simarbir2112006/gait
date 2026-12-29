# Gait by Piercroft

Make every session count.

Gait reads the Claude Code session files already on your computer and prints one screen: up to
three habits worth changing, with the numbers behind each. Run it again later to see whether
they changed. It runs offline, makes no model calls and prints no text from your sessions.

## Why not just `/usage` or `/insights`?

Use them. [`/usage`](https://code.claude.com/docs/en/costs) already gives recommendations on
paid plans and can act on some of them. Gait is for what they don't do:

- compare two periods, so you can see whether a change of habit showed up
- look at tool-level patterns: identical retries, repeated reads, oversized output, subagents
  reading the same things
- work from local files without a paid plan or a model call
- produce a report with no project names, paths or code in it

Other tools cover parts of this too ([comparison](docs/COMPETITIVE_ANALYSIS.md)).

## Get it

You need Python 3.11 or newer and nothing else. On some systems the command is `python3`; check
`python3 --version` first, because older versions are common.

```
git clone https://github.com/Simarbir2112006/gait
cd gait
python gait.py --demo        # made-up data, reads nothing
python gait.py               # your last 7 days
```

Or install the command: `pipx install git+https://github.com/Simarbir2112006/gait` (then
`gait-checkup`). All of the code is in [gait.py](gait.py), so you can read it first.

```
python gait.py --days 14
python gait.py --compare     # last 7 days against the 7 before
python gait.py --periods 2026-11-01:2026-11-07 2026-11-15:2026-11-21
python gait.py --config-dir /path/to/claude-config
```

Gait looks in `--config-dir`, then `CLAUDE_CONFIG_DIR`, then `~/.claude` and `~/.config/claude`.

## Example (made-up data, trimmed)

```
Analysis period: Last 7 days
Data coverage: Sufficient

YOUR RECOMMENDATIONS

1. Review repeated investigation
   Evidence: 18 of 120 reads and searches returned exactly what the same
   agent had already seen. Most in the session active from Sun 27 Dec
   02:08: 6.
   Try: Name the relevant files and give a narrower task, so there is
   less to rediscover.
```

The session time helps you find the worst case and judge for yourself.

## What it checks

| Recommendation | Looks for |
|---|---|
| Break retry loops | the same call failing again with no edit in between |
| Review repeated investigation | a read or search returning exactly what that agent already saw |
| Reduce large tool responses | tool output over 20K characters, or too big to show |
| Tighten subagent tasks | subagents repeating each other's reads |
| Review context management | many requests carrying over 300K input tokens |

A check without enough data says so instead of passing. Thresholds are starting guesses
([methodology](docs/DIAGNOSTIC_METHODOLOGY.md)).

## Comparing periods

`--compare` shows each rate with its counts, before and after, and which recommendations were
flagged in each. These are observations: easier work also means fewer failures. Claude Code
deletes session files after 30 days by default (`cleanupPeriodDays`), so you can only compare
what is still there. Gait saves nothing.

## Privacy

Gait reads `*.jsonl` files under your Claude Code `projects` folder. It makes no network
connections, starts no other programs, writes no files and follows no links out of that folder.
The report holds fixed text, numbers and the start time of your worst sessions. It does show how
much you work and when, so share it only if that is fine with you. Tests cover these points; see
[the privacy model](docs/PRIVACY_MODEL.md) for what they do and do not prove.

## Limits

- Claude Code's file format is internal and can change in any release.
- Output tokens can be undercounted, especially for subagents.
- Recorded tokens are not billed tokens or subscription-limit use.
- Searches done through chained shell commands (`cd x && grep`) are not recognised.
- Results from background subagents, instruction files and tool definitions are not assessed.
- Gait cannot tell whether a long session or a repeated step was justified.

## Platforms

Tests run on Windows, Linux and macOS with Python 3.11 and 3.14 (GitHub Actions), and pass on
WSL. It has been run on real session history on Windows only. Reports from macOS and Linux users
are welcome.

## Development

```
python -m unittest discover -s tests
```

[Contributing](CONTRIBUTING.md) and [security policy](SECURITY.md). **Never post a real
transcript in an issue.**

## License

[MIT](LICENSE). Gait is an independent tool by Piercroft, built with Claude Code. It is not
affiliated with or endorsed by Anthropic.
