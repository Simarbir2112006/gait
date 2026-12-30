<div align="center">

<img src="docs/assets/banner.svg" alt="Gait. Make every session count. By Simarbir Singh Sandhu." width="100%">

[![Stars](https://img.shields.io/github/stars/Simarbir2112006/gait?style=for-the-badge&label=stars&color=f37739&labelColor=202038&logo=github)](https://github.com/Simarbir2112006/gait/stargazers)
![Views](https://komarev.com/ghpvc/?username=simarbir-gait&label=VIEWS&color=422775&style=for-the-badge)
[![Release](https://img.shields.io/github/v/release/Simarbir2112006/gait?style=for-the-badge&color=a8461f&labelColor=202038)](https://github.com/Simarbir2112006/gait/releases)
[![Tests](https://img.shields.io/github/actions/workflow/status/Simarbir2112006/gait/test.yml?branch=main&style=for-the-badge&label=tests&labelColor=202038)](https://github.com/Simarbir2112006/gait/actions)

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#quick-start)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-2ea44f?style=flat-square)
![Network calls: none](https://img.shields.io/badge/network_calls-none-2ea44f?style=flat-square)
![Windows, macOS, Linux](https://img.shields.io/badge/Windows_%7C_macOS_%7C_Linux-tested_in_CI-545064?style=flat-square)
[![MIT](https://img.shields.io/badge/license-MIT-545064?style=flat-square)](LICENSE)

**Find out how you use Claude Code or Codex, change up to three habits, then check whether they changed.**

[Quick start](#quick-start) · [Codex](#codex) · [Docker](#docker) · [What it finds](#what-it-finds) · [Compare weeks](#compare-two-weeks) · [Privacy](#privacy) · [FAQ](#faq) · [Contribute](#contribute)

</div>

---

A token counter tells you how much usage you burned. It doesn't tell you that you
re-ran the same failing command nine times, or that one session pulled in half your build logs.

Gait does, for Claude Code and OpenAI Codex. It reads the session files already on your computer and prints one screen: what
happened, how often, which session was worst, and what to try instead.

<div align="center">
<img src="docs/assets/demo.svg" alt="Gait's demo report in a terminal, with two recommendations. All numbers are made up." width="760">
<br><sub>Real output of <code>--demo</code>. The numbers are made up.</sub>
</div>

## Quick start

You need [Git](https://git-scm.com/downloads) and [Python 3.11+](https://www.python.org/downloads/).

```bash
git clone https://github.com/Simarbir2112006/gait
cd gait
python gait.py --demo
```

On macOS and Linux, Python is usually `python3`. To update later, run `git pull` in the folder.

`--demo` uses made-up data and reads none of your files. Leave it off to check your own last 7
days.

<details>
<summary><b>Other ways: uv, pipx or one file</b></summary>

With [uv](https://docs.astral.sh/uv/), in one command:

```bash
uvx --from git+https://github.com/Simarbir2112006/gait gait-checkup --demo
```

```bash
pipx install git+https://github.com/Simarbir2112006/gait
gait-checkup --compare
```

Without Git, download the one file:

```bash
curl -O https://raw.githubusercontent.com/Simarbir2112006/gait/main/gait.py
python gait.py --demo
```
In Windows PowerShell, type `curl.exe` instead of `curl`.

</details>

<details>
<summary><b>All options</b></summary>

| Option | What it does |
|---|---|
| `--codex` | Check Codex sessions instead of Claude Code |
| `--days 14` | Look at a longer or shorter period (default 7) |
| `--until 2026-12-20` | End the period on a past day |
| `--compare` | Put this period next to the one before it |
| `--periods A:B C:D` | Compare two date ranges, such as `2026-12-01:2026-12-07 2026-12-08:2026-12-14` |
| `--config-dir DIR` | Use another Claude Code or Codex folder. Without it: `CLAUDE_CONFIG_DIR`, `~/.claude` and `~/.config/claude`, or for Codex `CODEX_HOME` and `~/.codex` |
| `--demo` | Use made-up data |

</details>

## Codex

Add `--codex`. Everything else works the same, including `--compare`.

```bash
python gait.py --codex
```

Codex compresses older sessions, and Python can only open those by itself from version 3.14. On
Python 3.11 to 3.13, Gait still runs and tells you how many it skipped. To include them, install one
optional package:

```bash
pip install backports.zstd
```

It is [a separate open-source project](https://github.com/rogdham/backports.zstd), not part of
Gait, and it will unpack your session files on your computer. Gait never needs it otherwise.

**Codex support is new.** It follows Codex's public source code and is tested on made-up sessions.
It has also run on one real history. If a report looks wrong, [tell me](https://github.com/Simarbir2112006/gait/issues/new/choose).

## Docker

Optional. It lets you run Gait with networking switched off and your sessions read-only, and it
includes Python 3.14.

```bash
docker build -t gait https://github.com/Simarbir2112006/gait.git
docker run --rm --network none gait --demo
```

<details>
<summary><b>Check your own sessions with Docker</b></summary>

Only the sessions folder is shared, so the container never sees your login files.

macOS and Linux:

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$HOME/.claude/projects:/data/projects:ro" gait
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$HOME/.codex/sessions:/data/sessions:ro" gait --codex
```

Windows PowerShell:

```powershell
docker run --rm --network none -v "$HOME\.claude\projects:/data/projects:ro" gait
docker run --rm --network none -v "$HOME\.codex\sessions:/data/sessions:ro" gait --codex
```

Times are in UTC unless you add your own zone, such as `-e TZ=Asia/Kolkata`.

</details>

## What it finds

| Habit | What Gait looks for | What it suggests |
|---|---|---|
| **Retry loops** | The same call failing again with no recorded edit in between | Pause and set one narrow debugging goal |
| **Repeated investigation** | A read or search returning exactly what that agent already saw | Name the files and narrow the task |
| **Large tool responses** | Output over 20K characters, or too big to show | Ask for filtered output |
| **Overlapping subagents** | Subagents repeating each other's reads | Give each its own area |
| **Heavy context** | Many requests carrying over 300K input tokens | Start fresh for unrelated work |

You see three at most. If a check lacks enough data, Gait says so and doesn't call it a pass.
The thresholds are starting guesses, all written down in the
[methodology](docs/DIAGNOSTIC_METHODOLOGY.md). Tell me where they're wrong.

## Compare two weeks

Change something, work for a week, then run:

```bash
python gait.py --compare
```

```text
Repeat reads per 100 reads
    before 29.4 (30/102), after 15.0 (18/120)
Unchanged retries per 100
    before 12.5 (15/120), after 0.0 (0/120)

YOUR RECOMMENDATIONS, BEFORE AND AFTER
Break retry loops
    before flagged, after not flagged
```

<sub>From <code>--demo --compare</code>, made-up data.</sub>

For Codex, use `--codex --compare`.

This shows what changed, not why. An easier week also has fewer failures. Claude Code deletes
session files after 30 days by default, so compare before they go.

## How it compares

| | Gait | `/usage` | `/insights` | [ccusage](https://ccusage.com/) |
|---|:---:|:---:|:---:|:---:|
| Suggests habits to change | ✅ | ✅ paid plans | ✅ | – |
| Compares two periods of habits | ✅ | – | – | – |
| Makes no model calls | ✅ | ✅ | – | ✅ |
| Shows token totals | ✅ | ✅ | – | ✅ |
| Shows cost and plan limits | – | ✅ | – | cost |

From each tool's public documentation on 30 December 2026; "–" means not documented there. They
work well together. `/usage` and `/insights` here are Claude Code commands. Gait's token totals
matched ccusage exactly: over 28 days of one real Claude Code history, and on made-up Codex
sessions.
More tools are in the [full comparison](docs/COMPETITIVE_ANALYSIS.md).

## How it works

```mermaid
flowchart TB
    A["Session files on your disk"] --> B["Read, and drop duplicates"]
    B --> C["Count patterns and apply five fixed rules"]
    C --> D["One screen, three tips at most"]
```

The whole tool is one file, [gait.py](gait.py). Read it before you run it. There is more in
[architecture](docs/ARCHITECTURE.md) and [data format](docs/DATA_FORMAT.md).

## Privacy

Session files can hold your code, keys and conversations, so Gait:

- makes no network connections and no model calls
- starts no other programs and writes no files
- never prints file names, commands, code or anything else from a session

The report does show how much you work, and when your worst sessions started. Share it only if
you're fine with that. The [tests](tests/test_privacy.py) plant fake secrets in every field and
fail if one shows up; the [privacy model](docs/PRIVACY_MODEL.md) says what that does and doesn't
prove.

The view counter at the top of this page counts loads of this README. It has nothing to do with
the tool.

## FAQ

<details>
<summary><b>Does it work with Cursor or Gemini CLI?</b></summary>

Not yet, only Claude Code and Codex. Other tools store sessions differently. If you want one supported,
say so in [Discussions](https://github.com/Simarbir2112006/gait/discussions).
</details>

<details>
<summary><b>Does it cover claude.ai, ChatGPT or cloud sessions?</b></summary>

No. It reads the session files Claude Code and Codex save on your own computer, and those live elsewhere.
</details>

<details>
<summary><b>Will it save me money or usage?</b></summary>

It should, if you follow the advice and it fits your work. Fewer repeated calls and smaller outputs
mean fewer tokens. If you pay per token, that lowers your bill. On a fixed plan, your limits should
last longer, but the price stays the same.

How much depends on your habits, and I haven't measured it, so there's no percentage here. Run
`--compare` after a week to see whether your own numbers moved.

</details>

<details>
<summary><b>What does it miss?</b></summary>

- Searches inside longer shell scripts (`cd folder && grep ...` is fine)
- What background subagents send back (Claude Code)
- Commands inside a Codex script, when Codex saved only the script
- Long context in Codex models that hold under 300K tokens
- Instruction files and tool definitions
- Whether a long session or a repeated step was the right call

Both file formats are internal and can change in any release.
</details>

<details>
<summary><b>How do you know whether anyone uses it?</b></summary>

I mostly don't. Gait has no telemetry. If it helped, or got something wrong, a star or a note in
[Discussions](https://github.com/Simarbir2112006/gait/discussions) is how I find out.
</details>

## Contribute

The most useful thing you can send is a recommendation that was wrong for your work. Reports from
macOS and Linux matter most, because real-history testing so far has only been on Windows.

- [Report wrong advice or a bug](https://github.com/Simarbir2112006/gait/issues/new/choose)
- [Ask or suggest something](https://github.com/Simarbir2112006/gait/discussions)
- [Contributing guide](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md)

```bash
python -m unittest discover -s tests
```

**Never post a real session file.**

<div align="center">

<details>
<summary><b>Star history</b></summary>

[![Star history](https://api.star-history.com/svg?repos=simarbir2112006/gait&type=Date)](https://star-history.com/#Simarbir2112006/gait&Date)

</details>

---

### Made by [Simarbir Singh Sandhu](https://github.com/Simarbir2112006)

[GitHub](https://github.com/Simarbir2112006) · [LinkedIn](https://www.linkedin.com/in/simarbir-singh-sandhu/)

<sub><a href="LICENSE">MIT</a> licence. Not affiliated with or endorsed by Anthropic or OpenAI.</sub>

</div>
