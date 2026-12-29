# Diagnostic methodology

All rules are deterministic and offline. **Every threshold is an engineering guess** to be
revised with feedback. A rule that lacks its minimum sample stays silent. A report with fewer
than 20 requests gives no recommendations.

At most three findings are shown, ordered by observed value divided by threshold ("strength").
At 2x or more the label is "strong", otherwise "moderate". No score, no savings estimate.

| Rule | Signal | Minimum sample | Fires when | Not counted / exceptions | Limits |
|---|---|---|---|---|---|
| Context management | Main-session requests with 150K+ input tokens | 50 main requests | 10+ such requests and 25%+ of requests | Subagents; context after compaction is naturally smaller | Long context can be right for the task. On 1M-context models 150K is common |
| Repeated investigation | Same read or search, same result, same agent | 30 reads/searches | 5+ repeats and 10+ per 100 | Changed result, other line range, after an edit or compaction, other agent or session | Shell reads (`cat`, `grep`) are not seen |
| Retry loops | Failed call identical to an earlier failure; runs of 3+ failures | 30 results | 3+ retries and 1+ per 100, or 3+ runs and 0.5+ per 100 | Only `is_error`; a successful edit or command clears the memory | A rejected permission prompt is also `is_error`; polling a failing test can be intentional |
| Large tool responses | Result text over 20K characters | 30 results | 5+ and 3+ per 100 | Subagent returns (next rule), images, empty reads | Characters, not tokens |
| Subagent tasks | (a) subagent return over 20K characters; (b) subagent read repeating another agent's in the session | (a) 5 subagent calls | (a) 3+ returns and 20%+; (b) 10+ reads and 30%+ | Light overlap | Independent review by several agents is legitimate |

Comparison shows the same signals as rates with fixed denominators, "n/a" below the minimum, and
a warning when request counts differ by more than 2x.

Not assessed in V1: instruction payloads and unused configured tools.
