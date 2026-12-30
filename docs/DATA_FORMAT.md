# Claude Code transcript format, as Gait reads it

Checked 2026-12-30. Anthropic documents the location but says the entry format is internal and
changes between versions. "Official" below means documented; "observed" means seen in third-party
parsers, public issues, or record-type counts from one real Windows history.

## Location (official)

- `~/.claude/projects/<project>/<session>.jsonl`; `CLAUDE_CONFIG_DIR` moves the base
  ([sessions](https://code.claude.com/docs/en/sessions),
  [directory](https://code.claude.com/docs/en/claude-directory)).
- Subagents: `<session>/subagents/`. Large outputs: `<session>/tool-results/` (not read).
- Set-aside copies `*.orphaned-*` and `*.superseded-*` are skipped.
- Files are removed after `cleanupPeriodDays` (default 30).

Gait also accepts a comma-separated `CLAUDE_CONFIG_DIR` and `~/.config/claude` (observed in
[ccusage](https://github.com/ccusage/ccusage)).

## Fields used (observed)

| Field | Use |
|---|---|
| `type`, `timestamp`, `uuid` | classify and date records |
| `message.id`, `requestId` | one request per pair |
| `message.usage.*` | token counts ([definitions](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)) |
| `message.content[]` `tool_use` / `tool_result` | calls and results; `is_error` is the only failure signal |
| `isSidechain`, `agentId`, `subagents/` | main or subagent |
| `system` + `subtype: compact_boundary` | context reset |
| `isApiErrorMessage`, model `<synthetic>` | excluded |

Total input = `input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens`.

## Duplicates

One response is written as several records with the same ids; resumes and forks copy records.
Requests are keyed by `(message.id, requestId)` (without a request id: message id, session id), keeping the copy with the largest usage and preferring the main session. Tool calls
and results are keyed by their own id across all files. A parent's subagent summary
(`toolUseResult` totals) is never read, so it is not counted twice.

## Known ambiguities

- Output tokens may be a placeholder, mostly in subagent files
  ([issue](https://github.com/anthropics/claude-code/issues/84223)).
- A copied record whose `requestId` was rewritten would count twice.
- Rewound branches stay in the file and are counted.
- A large output saved to `tool-results/` appears only as a short `<persisted-output>` stub,
  which Gait counts as a large response.
- Whether all versions record instruction files or tool definitions is unknown, so Gait does
  not assess them.

## Record types ignored on purpose

See `QUIET_TYPES` in `gait.py`. Any other type is counted and reported as unrecognised.

Tested variants: the synthetic records in `tests/`, and one real Windows history.

# Codex session format, as Gait reads it

Checked 2026-12-30 against the public source of
[openai/codex `rust-v0.180.0`](https://github.com/openai/codex/tree/rust-v0.180.0). The format is
internal. Gait's reading is tested on made-up files. It has also run on one
real history. The first run recognised too few reads; counting plain read commands that Codex labels
`unknown` fixed that in 1.2.0.

- Location: `sessions/` and `archived_sessions/` under `CODEX_HOME`, default `~/.codex`. Files are
  `rollout-*.jsonl` or, once compressed, `rollout-*.jsonl.zst`. If both exist, the plain one is read.
- Each line has `timestamp`, `type`, `payload` and sometimes `ordinal`.

| Record | Use |
|---|---|
| `session_meta` (first one) | thread id, main or subagent, where inherited history ends |
| `token_usage_record` | one model request, keyed by `response_id` |
| `event_msg` / `token_count` | the same, in files or parts without the record above; unchanged totals are skipped |
| `response_item` calls and outputs | calls the model made; exit code read from the text before `Output:` |
| `event_msg` / `item_completed` | commands, patches and MCP calls run inside a script, with exit codes |
| `compacted` | context reset |

- `input_tokens` includes cached input, so Gait subtracts it: new = input - cached - cache writes.
- Recent models send a script that runs several commands. Older history modes save only the script.
  Its commands are then invisible, and Gait reports "not enough data" for those checks.
- Output of a command inside a script goes to the script. Only the script's own output counts
  towards large responses.
- Exit code 1 from a search means "no match" and is not a failure. Commands the user typed, and
  rejected or aborted calls, are ignored.
- Any patch clears all remembered reads, so repeats are undercounted, never overcounted.
- A fork's copied history is matched to its parent. If the parent file is outside the period or
  deleted, copied activity can still be counted.
