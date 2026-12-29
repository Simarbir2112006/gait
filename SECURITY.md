# Security policy

Report vulnerabilities and privacy leaks privately, using "Report a vulnerability" on the
repository's Security tab. Do not open a public issue for them.

**Never attach a real Claude Code or Codex transcript.** Transcripts can hold source code, keys and
personal data. Reproduce the problem with a small made-up `.jsonl` (see `tests/synth.py`), or
describe the fields involved.

Gait's promises, any breach of which is a security bug: no network use, no subprocesses, no file
writes, no reading outside the chosen `projects` folder, and no transcript content in any output.
