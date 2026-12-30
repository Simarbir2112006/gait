# Privacy model

**Threat:** transcripts hold secrets and hostile text; the report may be shared publicly.

| Promise | How | Test (`tests/test_privacy.py`) |
|---|---|---|
| Nothing from a transcript is printed | Output is fixed strings, integers and session start times; names and ids are never carried to the report | Fabricated secrets in every field, including escape codes, then searched for in all output |
| No errors leak paths or content | One catch-all printing only the error class and line number; argument values are not echoed | Forced crash and bad arguments |
| No network, processes or writes | No such code | Python audit hook fails on socket, subprocess, write and delete events |
| Nothing changes on disk | Read-only | File hashes and times compared before and after |
| No escape from the scan folder | Links and junctions are skipped | Junction (Windows) or symlinks |
| Nothing is kept | Hashes and text live in memory only | No write calls |

If `--config-dir` or `CLAUDE_CONFIG_DIR` points at a network share, the operating system
reads it over the network. Gait itself opens no connections.

If you install the optional `backports.zstd` package, Gait uses it to unpack compressed Codex
sessions on Python 3.11 to 3.13. It is outside code that then sees those files.

Limits of the evidence: tests show the absence of these behaviours on the inputs tried, not for
all inputs. The audit hook sees Python-level events. Counts and session times reveal
how much and when you work, so share the report only if you are happy with that. Python itself may write
`__pycache__` next to `gait.py` when installed as a module.
