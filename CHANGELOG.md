# Changelog

This project uses [semantic versioning](https://semver.org/). Changes to report layout or to how
a recommendation is decided are noted as such.

## 1.1.1 (2026-12-30)

- Credit and artwork name only the author. No change to any number.

## 1.1.0 (2026-12-30)

Changes how some patterns are counted, so rates can differ from 1.0.0.

- Searches written as `cd folder && grep ...` are now seen.
- A rejected or cancelled call is ignored. Before, a rejected edit counted as a successful one.
- A comparison says "not enough data" for the earlier period too, not "not flagged".
- The report credits its author, and `--help` shows the command you typed.
- New README, artwork, citation file and code of conduct.

## 1.0.0 (2026-12-30)

- First release: report, five diagnostic rules, period comparison, demo mode.
