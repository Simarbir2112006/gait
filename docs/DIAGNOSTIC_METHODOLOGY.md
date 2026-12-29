# Diagnostic methodology

All rules are deterministic and offline. **Every threshold is an engineering guess** to be
revised with feedback. A report with fewer than 50 requests gives no recommendations. A rule
without its minimum sample is listed as "not enough data", never as passed.

At most three findings are shown, in the fixed order below: the most directly fixable habit
first, context size last because it can be legitimate. There is no score, severity label or
savings estimate. Each finding names the start time of the session with the most occurrences.

| Rule | Minimum sample | Fires when | Not counted | Limits |
|---|---|---|---|---|
| Retry loops | 30 results | 3+ failed calls identical to an earlier failure, and 1+ per 100 | Only `is_error`; rejected and cancelled calls ignored; a successful edit, or success of the same call, clears the memory. Shell calls are compared by command, not description | Polling a failing test on purpose looks the same, and so does an edit made outside Claude Code. Rejection wording may change |
| Repeated investigation | 30 reads/searches | 5+ repeats and 10+ per 100 | Changed result, other line range, after an edit or compaction, other agent or session | Shell counts only simple `cat grep rg find ls head tail wc` commands, optionally after `cd folder &&`, without `> ; &` or line breaks |
| Large tool responses | 30 results | 5+ and 3+ per 100 over 20K characters, or saved to file (`<persisted-output>`) | Subagent returns | Characters, not tokens. Spill marker is observed, not documented |
| Subagent tasks | 30 subagent reads | 10+ reads repeating another agent's in the session, and 30%+ | Light overlap | Independent review by several agents is legitimate |
| Context management | 50 main requests | 10+ requests with 300K+ input tokens, and 25%+ | Subagents | 1M-window models compact near 400K; 200K-window models can never trigger this |

Comparison shows rates with their counts, "n/a" below the minimum, a warning when requests,
reads or results differ by more than 2x, and which rules fired in each period.

Not assessed: instruction payloads, unused configured tools, and what background subagents
return (it arrives as a notification whose format has not been verified).
