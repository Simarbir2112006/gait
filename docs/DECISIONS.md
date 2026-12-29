# Decisions

| Decision | Reason |
|---|---|
| Name: Gait (brief said Checkup) | Owner's choice. PyPI name `gait-checkup` because `gait` is taken |
| Python 3.11+ | 3.10 reached end of life in October 2026; 3.11 parses `Z` timestamps natively |
| One file, standard library only | Easy to inspect; nothing to install |
| No JSON output, no colour | Plain text covers V1; less surface to keep private |
| No saved baselines | The brief forbids automatic persistence |
| Demo data generated in memory | No files written, nothing to ship |
| `--periods START:END START:END` | Explicit ranges without extra flags |
| Failures only from `is_error` | Matching the word "error" gives false positives |
| Private repository until the owner approves release | Publishing needs approval |
