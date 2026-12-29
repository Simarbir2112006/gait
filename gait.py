#!/usr/bin/env python3
"""Gait by Piercroft: a local, read-only checkup of your AI coding habits.

No network, no subprocesses, no file writes. Transcript text is only held in
memory long enough to count and compare it; the report prints fixed labels and
numbers, never anything copied from a transcript.

Reading order: find files -> parse -> measure -> rules -> report -> command line.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import statistics
import sys
import textwrap
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

__version__ = "1.0.0"

# Thresholds are starting hypotheses, not validated facts. See docs/DIAGNOSTIC_METHODOLOGY.md.
LARGE_CONTEXT = 300_000      # input tokens per request; 1M-window models compact near 400K
LARGE_RESULT = 20_000        # characters returned by one tool call
MIN_REQUESTS = 50            # below this the whole report is "insufficient"
MAX_LINE = 32 * 1024 * 1024  # characters; longer lines are skipped, not loaded
RETENTION_DAYS = 30          # Claude Code's default transcript clean-up

KINDS = {"Read": "read", "Grep": "search", "Glob": "search", "Edit": "edit",
         "MultiEdit": "edit", "Write": "edit", "NotebookEdit": "edit",
         "Agent": "agent", "Task": "agent"}
QUIET_TYPES = {"attachment", "summary", "ai-title", "last-prompt", "mode",
               "file-history-snapshot", "fork-context-ref", "progress",
               "queue-operation", "permission-mode", "custom-title", "agent-name",
               # seen in real histories (2026-12); none of them carries usage or tool calls
               "data-flow-records", "api-request", "api-request-blob", "api-request-route",
               "api-request-shape", "atis-latch", "call-started", "relocated", "tools-used",
               "bridge-session", "file-history-delta", "cost-state", "derived-from",
               "artifact-autoreact-ledger", "denial-counts"}
# shell commands that only look at things; counted as reads so repeats show up
LOOKING = {"cat", "grep", "rg", "find", "ls", "head", "tail", "wc"}
# results that mean "not run", not "failed" (harness wording, may change)
NOT_RUN = ("The user doesn't want to proceed", "<tool_use_error>Cancelled",
           "<tool_use_error>Sibling tool call errored")
SPILLED = "<persisted-output>"  # output too big to show: saved to a file, preview returned
TOKEN_FIELDS = ("input_tokens", "cache_creation_input_tokens",
                "cache_read_input_tokens", "output_tokens")


# --- finding files -----------------------------------------------------------

def config_dirs(explicit=None, env=None):
    """--config-dir beats CLAUDE_CONFIG_DIR beats the default locations."""
    env = os.environ if env is None else env
    if explicit:
        return list(explicit)
    if env.get("CLAUDE_CONFIG_DIR"):
        return [p.strip() for p in env["CLAUDE_CONFIG_DIR"].split(",") if p.strip()]
    xdg = env.get("XDG_CONFIG_HOME") or os.path.join("~", ".config")
    return [os.path.join("~", ".claude"), os.path.join(xdg, "claude")]


def _is_link(path, real_parent):
    """True for symlinks and Windows junctions, which os.walk would otherwise follow."""
    expected = os.path.join(real_parent, os.path.basename(path))
    return os.path.normcase(os.path.realpath(path)) != os.path.normcase(expected)


def find_transcripts(dirs, stats):
    """Yield (path, project_relative_parts) for every transcript under <dir>/projects."""
    seen = set()
    for base in dirs:
        base = os.path.expanduser(base)
        nested = os.path.join(base, "projects")
        if os.path.basename(os.path.normpath(base)) != "projects" or os.path.isdir(nested):
            base = nested  # --config-dir may also name the projects folder itself
        root = os.path.realpath(base)
        if root in seen or not os.path.isdir(root):
            continue
        seen.add(root)

        def unreadable(_error):
            stats["unreadable"] += 1

        for folder, subdirs, files in os.walk(root, onerror=unreadable):
            subdirs[:] = sorted(d for d in subdirs if d != "tool-results"
                                and not _is_link(os.path.join(folder, d), folder))
            for name in sorted(files):
                path = os.path.join(folder, name)
                if (not name.endswith(".jsonl") or name == "journal.jsonl"
                        or ".orphaned-" in name or _is_link(path, folder)):
                    continue
                yield path, os.path.relpath(path, root).split(os.sep)


def _read(handle, stats):
    try:
        return handle.readline(MAX_LINE)
    except OSError:
        stats["unreadable"] += 1
        return ""


def _lines(handle, stats):
    while True:
        line = _read(handle, stats)
        if not line:
            return
        if len(line) >= MAX_LINE and not line.endswith("\n"):
            while line and not line.endswith("\n"):
                line = _read(handle, stats)
            stats["oversized"] += 1
            continue
        yield line


def file_sources(dirs, start, stats):
    """Yield (file_id, is_subagent, session_id, lines) for files touched since `start`."""
    for number, (path, parts) in enumerate(find_transcripts(dirs, stats)):
        sub = "subagents" in parts or parts[-1].startswith("agent-")
        if "subagents" in parts:
            session = tuple(parts[:parts.index("subagents")])
        else:
            session = tuple(parts[:-1]) + (parts[-1][:-len(".jsonl")],)
        try:
            info = os.stat(path)
            if info.st_mtime < start.timestamp():
                continue
            if not stat.S_ISREG(info.st_mode):  # opening a named pipe would hang
                stats["unreadable"] += 1
                continue
            handle = open(path, encoding="utf-8-sig", errors="replace")
        except OSError:
            stats["unreadable"] += 1
            continue
        stats["files"] += 1
        with handle:
            yield number, sub, session, _lines(handle, stats)


# --- parsing -----------------------------------------------------------------

def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) else ""


def _count(value):
    ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10**12
    return value if ok else None


def _digest(value):
    return hashlib.blake2b(value.encode("utf-8", "surrogatepass"), digest_size=16).digest()


def _when(value):
    try:
        stamp = datetime.fromisoformat(_text(value))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _usage(raw):
    """Return the four token counts, or None when the record does not carry usage."""
    raw = _dict(raw)
    counts = [_count(raw.get(field)) for field in TOKEN_FIELDS]
    if counts[0] is None or counts[3] is None:
        return None
    if not counts[1]:
        counts[1] = sum(_count(v) or 0 for v in _dict(raw.get("cache_creation")).values())
    return tuple(c or 0 for c in counts)


def _result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(_text(_dict(block).get("text")) for block in content)
    return ""


def new_stats():
    return dict.fromkeys(("files", "records", "recognised", "malformed", "unsupported",
                          "unreadable", "oversized", "undated"), 0)


def parse(sources, start, end, stats):
    """Collect de-duplicated requests, tool calls and results dated in [start, end)."""
    requests, calls, results, compactions = {}, {}, {}, set()
    epochs = {}  # thread -> number of compactions seen so far
    earlier = set()  # requests that began before this window
    started = {}  # session -> first time seen in this window
    for file_id, file_is_sub, session, lines in sources:
        for line in lines:
            if not line.strip():
                continue
            stats["records"] += 1
            try:
                record = json.loads(line)
            except (ValueError, RecursionError):
                record = None
            if not isinstance(record, dict):
                stats["malformed"] += 1
                continue
            kind = _text(record.get("type"))
            if kind not in ("user", "assistant", "system"):
                if kind not in QUIET_TYPES:
                    stats["unsupported"] += 1
                continue
            stats["recognised"] += kind != "system"
            stamp = _when(record.get("timestamp"))
            if stamp is None:
                stats["undated"] += 1
                continue
            sub = file_is_sub or record.get("isSidechain") is True
            thread = (file_id, _text(record.get("agentId")), sub)
            inside = start <= stamp < end
            if inside and (session not in started or stamp < started[session]):
                started[session] = stamp

            if kind == "system":
                if record.get("subtype") == "compact_boundary":
                    mark = _text(record.get("uuid")) or (thread, stamp)
                    if mark not in compactions:
                        epochs[thread] = epochs.get(thread, 0) + 1
                        if inside:
                            compactions.add(mark)
                continue
            if stamp >= end:
                continue

            message = _dict(record.get("message"))
            content = message.get("content")
            blocks = [_dict(b) for b in content] if isinstance(content, list) else []

            if kind == "assistant":
                if record.get("isApiErrorMessage") is True or message.get("model") == "<synthetic>":
                    continue
                message_id = _text(message.get("id"))
                if message_id:
                    request_id = _text(record.get("requestId"))
                    key = (message_id, request_id or _text(record.get("sessionId")))
                else:
                    key = _text(record.get("uuid")) or (thread, stats["records"])
                if not inside:
                    earlier.add(key)
                    continue
                usage = _usage(message.get("usage"))
                seen = requests.get(key)
                if key in earlier:
                    pass
                elif seen is None:
                    requests[key] = {"usage": usage, "sub": sub, "thread": thread,
                                     "session": session}
                else:  # streaming snapshot or copy: keep the fullest usage, prefer main
                    if usage and (not seen["usage"] or sum(usage) > sum(seen["usage"])):
                        seen["usage"] = usage
                    if seen["sub"] and not sub:
                        seen.update(sub=False, thread=thread, session=session)

            if not inside:
                continue
            for block in blocks:
                if block.get("type") == "tool_use":
                    call_id = _text(block.get("id"))
                    if not call_id or call_id in calls:
                        continue
                    name, args = _text(block.get("name")), _dict(block.get("input"))
                    path = _text(args.get("file_path") or args.get("notebook_path"))
                    kind_of = KINDS.get(name, "other")
                    if name in ("Bash", "PowerShell"):
                        command = _text(args.get("command"))
                        words = command.split(None, 1)
                        looking = (words and words[0] in LOOKING
                                   and not any(mark in command for mark in (">", ";", "&")))
                        kind_of = "search" if looking else "shell"
                        args = {"command": command}  # the description varies between retries
                    calls[call_id] = {
                        "kind": kind_of,
                        "signature": _digest(json.dumps([name, args], sort_keys=True)),
                        "path": _digest(path) if path else None,
                        "thread": thread, "session": session, "sub": sub,
                        "epoch": epochs.get(thread, 0)}
                elif block.get("type") == "tool_result":
                    call_id = _text(block.get("tool_use_id"))
                    if call_id and call_id not in results:
                        text = _result_text(block.get("content"))
                        results[call_id] = (
                            block.get("is_error") is True and not text.startswith(NOT_RUN),
                            len(text), _digest(text), text.startswith(SPILLED))
    return {"requests": list(requests.values()), "calls": calls, "results": results,
            "compactions": len(compactions), "started": started, "stats": stats}


# --- measuring ---------------------------------------------------------------

def measure(data):
    """Turn parsed data into plain numbers."""
    requests, calls, results = data["requests"], data["calls"], data["results"]
    tokens = [sum(r["usage"][i] for r in requests if r["usage"]) for i in range(4)]
    context = [(r, sum(r["usage"][:3])) for r in requests if r["usage"] and not r["sub"]]
    where = {key: Counter() for key in ("large_context", "repeats", "retries", "big",
                                        "shared_reads")}  # per session, to name the worst
    where["large_context"].update(r["session"] for r, size in context if size >= LARGE_CONTEXT)

    reads = failed = responses = sub_reads = 0
    seen = {}       # thread -> {signature: (result digest, path)} since last reset
    failing = {}    # thread -> signatures that failed and have not been changed since
    readers = {}    # (session, signature, digest) -> threads that read it
    epochs = {}
    for call_id, call in calls.items():
        thread, kind, signature = call["thread"], call["kind"], call["signature"]
        session = call["session"]
        if epochs.get(thread) != call["epoch"]:  # compaction: re-reading is legitimate
            epochs[thread] = call["epoch"]
            seen[thread] = {}
        known = seen.setdefault(thread, {})
        bad = failing.setdefault(thread, set())

        if kind in ("read", "search"):
            reads += 1
        result = results.get(call_id)
        if result is None:
            continue
        error, size, digest, spilled = result
        responses += 1
        if kind != "agent" and (spilled or size >= LARGE_RESULT):
            where["big"][session] += 1

        if error:
            failed += 1
            where["retries"][session] += signature in bad
            bad.add(signature)
            continue
        bad.discard(signature)
        if kind == "edit":  # the edited file, and any search, may now differ
            for old, (_, path) in list(known.items()):
                if path is None or path == call["path"]:
                    del known[old]
            bad.clear()
        if kind in ("read", "search"):
            previous = known.get(signature)
            where["repeats"][session] += previous is not None and previous[0] == digest
            known[signature] = (digest, call["path"])
            group = readers.setdefault((session, signature, digest), set())
            if call["sub"]:
                sub_reads += 1
                where["shared_reads"][session] += any(other != thread for other in group)
            group.add(thread)

    worst = {}
    for key, counts in where.items():
        if counts and max(counts.values()):
            session, count = max(counts.items(), key=lambda item: item[1])
            worst[key] = (data["started"][session], count)

    active = requests + list(calls.values())
    return {
        "sessions": len({a["session"] for a in active if not a["sub"]}),
        "subagents": len({a["thread"] for a in active if a["sub"]}),
        "requests": len(requests),
        "main_requests": len(context),
        "sub_requests": sum(r["sub"] for r in requests),
        "no_usage": sum(not r["usage"] for r in requests),
        "calls": len(calls), "tokens": tokens,
        "median_context": int(statistics.median(s for _, s in context)) if context else 0,
        "large_context_sessions": sum(1 for n in where["large_context"].values() if n),
        "compactions": data["compactions"], "worst": worst,
        "reads": reads, "failed": failed, "responses": responses, "sub_reads": sub_reads,
        **{key: sum(counts.values()) for key, counts in where.items()},
    }


def rate(part, whole):
    return 100.0 * part / whole if whole else 0.0


def quality(m, stats):
    """Return (label, warnings)."""
    warnings = []
    for count, text in ((stats["unreadable"], "files or folders could not be read"),
                        (stats["malformed"], "lines in the files read were malformed or cut off"),
                        (stats["oversized"], "oversized lines were skipped"),
                        (stats["unsupported"], "records had an unrecognised type"),
                        (stats["undated"], "records had no usable timestamp"),
                        (m["no_usage"], "requests had no usage data (not counted as zero)")):
        if count:
            warnings.append(f"{count:,} {text}.")
    if stats["records"] and not stats["recognised"]:
        return "Unsupported transcript format", warnings
    if m["requests"] < MIN_REQUESTS:
        return "Insufficient", warnings
    lines = max(stats["records"], 1)
    partial = (stats["unreadable"] or stats["oversized"]
               or (stats["malformed"] + stats["undated"]) / lines > 0.01
               or stats["unsupported"] / lines > 0.10
               or m["no_usage"] / m["requests"] > 0.05)
    return ("Partial" if partial else "Sufficient"), warnings


# --- diagnostic rules --------------------------------------------------------

# (title, smallest sample needed to judge: (measure, count)). Order is priority:
# the most directly fixable habit first, context size last because it can be legitimate.
RULES = (
    ("Break retry loops", ("responses", 30)),
    ("Review repeated investigation", ("reads", 30)),
    ("Reduce large tool responses", ("responses", 30)),
    ("Tighten subagent tasks", ("sub_reads", 30)),
    ("Review context management", ("main_requests", 50)),
)


def _worst(m, key):
    if key not in m["worst"]:
        return ""
    stamp, count = m["worst"][key]
    return f" Most in the session active from {stamp.astimezone():%a %d %b %H:%M}: {count:,}."


def not_judged(m):
    return [title for title, (key, minimum) in RULES if m[key] < minimum]


def diagnose(m):
    """Return up to three (title, evidence, advice), in the order of RULES."""
    found = {}

    retry_rate = rate(m["retries"], m["responses"])
    if m["retries"] >= 3 and retry_rate >= 1:
        found["Break retry loops"] = (
            f"{m['retries']:,} failed calls repeated an identical earlier failure with no "
            "edit in between." + _worst(m, "retries"),
            "When the same failure comes back, pause and set one narrow debugging goal "
            "before continuing.")

    if m["repeats"] >= 5 and rate(m["repeats"], m["reads"]) >= 10:
        found["Review repeated investigation"] = (
            f"{m['repeats']:,} of {m['reads']:,} reads and searches returned exactly what the "
            "same agent had already seen." + _worst(m, "repeats"),
            "Name the relevant files and give a narrower task, so there is less to rediscover.")

    per_100 = rate(m["big"], m["responses"])
    if m["big"] >= 5 and per_100 >= 3:
        found["Reduce large tool responses"] = (
            f"{m['big']:,} tool responses were over {LARGE_RESULT // 1000}K characters or too "
            f"big to show ({per_100:.0f} per 100)." + _worst(m, "big"),
            "Ask for filtered or summarised command output, and read only the part of a "
            "file you need.")

    overlap = rate(m["shared_reads"], m["sub_reads"])
    if m["shared_reads"] >= 10 and overlap >= 30:
        found["Tighten subagent tasks"] = (
            f"{m['shared_reads']:,} subagent reads ({overlap:.0f}%) repeated another agent's "
            "read in the same session." + _worst(m, "shared_reads"),
            "Give each subagent its own area and ask for short findings. Some overlap "
            "between agents is normal.")

    share = rate(m["large_context"], m["main_requests"])
    if m["large_context"] >= 10 and share >= 25:
        found["Review context management"] = (
            f"{m['large_context']:,} main-session requests ({share:.0f}%) carried over "
            f"{LARGE_CONTEXT // 1000}K input tokens, across {m['large_context_sessions']} "
            "session(s)." + _worst(m, "large_context"),
            "When you switch to an unrelated task, start a fresh session. Long context is "
            "fine when the task really needs it.")

    return [(title, *found[title]) for title, (key, minimum) in RULES
            if title in found and m[key] >= minimum][:3]


# --- report ------------------------------------------------------------------

def compact(number):
    for size, suffix in ((10**9, "B"), (10**6, "M"), (10**3, "K")):
        if number >= size:
            return f"{number / size:.1f}{suffix}"
    return str(number)


def width():
    return max(32, min(shutil.get_terminal_size((72, 24)).columns, 72))


def wrap(text, indent=""):
    return textwrap.wrap(text, width(), initial_indent=indent, subsequent_indent=indent)


def row(label, value):
    return f"{label:<{min(34, width() - 12)}}{value:>10}"


HEADER = ["GAIT BY PIERCROFT", "Make every session count.", ""]


def footer():
    return ["", "PRIVACY", "Local analysis. No data sent anywhere.",
            "No source code or identifiers included.", "",
            *wrap("Recorded tokens may not match what counts against your subscription "
                  "limits."), "",
            *wrap("Independent tool by Piercroft. Not affiliated with Anthropic.")]


def report(data, period, notes=()):
    m = measure(data)
    status, warnings = quality(m, data["stats"])
    out = HEADER + [f"Analysis period: {period}", f"Data coverage: {status}"]
    for warning in [*notes, *warnings]:
        out += wrap(warning, "  ")
    out += ["", "ACTIVITY",
            row("Sessions analyzed", f"{m['sessions']:,}"),
            row("Subagent sessions", f"{m['subagents']:,}"),
            row("Recorded model requests", f"{m['requests']:,}"),
            row("Recorded tool calls", f"{m['calls']:,}"),
            "", "RECORDED TOKEN ACTIVITY"]
    if m["requests"] > m["no_usage"]:
        labels = ("New input", "Input written to cache", "Input reused from cache",
                  "Output (may be undercounted)")
        out += [row(label, compact(n)) for label, n in zip(labels, m["tokens"])]
    else:
        out.append("No usage data recorded.")
    out += ["", "YOUR RECOMMENDATIONS"]
    findings = diagnose(m) if status in ("Sufficient", "Partial") else []
    for number, (title, evidence, advice) in enumerate(findings, 1):
        out += [""] + wrap(f"{number}. {title}")
        out += wrap("Evidence: " + evidence, "   ") + wrap("Try: " + advice, "   ")
    if not findings:
        if status == "Insufficient":
            out += wrap(f"Not enough activity to judge (at least {MIN_REQUESTS} requests are "
                        "needed). Try a longer period with --days.")
        elif status == "Unsupported transcript format":
            out += wrap("These files are in a format Gait does not recognise, so no "
                        "conclusions were drawn.")
        else:
            out += wrap("Nothing crossed a threshold in the checks that had enough data.")
    missing = not_judged(m) if status in ("Sufficient", "Partial") else []
    if missing:
        out += [""] + wrap("Not enough data to check: " + ", ".join(missing) + ".")
    out += [""] + wrap("Not assessed: instruction files, tool definitions, results from "
                       "background subagents.")
    return "\n".join(out + footer())


def comparison(before, after, label_before, label_after, notes=()):
    """Side-by-side rates for two periods. Observations only, never causes."""
    sides = []
    for data in (before, after):
        m = measure(data)
        sides.append((m, *quality(m, data["stats"])))
    (a, status_a, warn_a), (b, status_b, warn_b) = sides
    out = HEADER + [f"Before: {label_before} ({status_a})", f"After:  {label_after} ({status_b})"]
    for warning in [*notes, *(f"Before: {w}" for w in warn_a), *(f"After: {w}" for w in warn_b)]:
        out += wrap(warning, "  ")
    usable = all(s in ("Sufficient", "Partial") for s in (status_a, status_b))
    uneven = any(max(a[k], b[k]) > 2 * min(a[k], b[k])
                 for k in ("requests", "reads", "responses") if a[k] and b[k])
    if uneven:
        out += wrap("The amount of activity differs by more than 2x between the periods, so "
                    "the workloads may not be comparable.", "  ")

    def cell(m, part, whole, minimum):
        if m[whole] < minimum:
            return "n/a"
        return f"{rate(m[part], m[whole]):.1f} ({m[part]:,}/{m[whole]:,})"

    def pair(label, x, y):
        return [label, *wrap(f"before {x}, after {y}", "    ")]

    out += [""]
    for label, key in (("Sessions", "sessions"), ("Model requests", "requests"),
                       ("Tool calls", "calls")):
        out += pair(label, f"{a[key]:,}", f"{b[key]:,}")
    if usable:
        out.append("")
        for label, part, whole, minimum in (
                ("Repeat reads per 100 reads", "repeats", "reads", 30),
                ("Failed calls per 100 responses", "failed", "responses", 30),
                ("Unchanged retries per 100", "retries", "responses", 30),
                ("Large responses per 100", "big", "responses", 30),
                ("Requests over 300K context %", "large_context", "main_requests", 50),
                ("Subagent share of requests %", "sub_requests", "requests", MIN_REQUESTS)):
            out += pair(label, cell(a, part, whole, minimum), cell(b, part, whole, minimum))
        out += pair("Median input context",
                    compact(a["median_context"]) if a["main_requests"] else "n/a",
                    compact(b["median_context"]) if b["main_requests"] else "n/a")
        out += ["", "YOUR RECOMMENDATIONS, BEFORE AND AFTER"]
        flagged = [{f[0] for f in diagnose(m)} for m in (a, b)]
        changed = [title for title, _ in RULES if title in flagged[0] | flagged[1]]
        for title in changed:
            after_text = ("flagged" if title in flagged[1]
                          else "not enough data" if title in not_judged(b) else "not flagged")
            out += pair(title, "flagged" if title in flagged[0] else "not flagged", after_text)
        if not changed:
            out.append("Nothing was flagged in either period.")
        out += [""] + wrap("These are observed changes, not proof of cause. Easier or harder "
                           "work moves these numbers too, and they do not translate into a "
                           "set amount of subscription usage saved.")
    else:
        out += [""] + wrap("Not enough data in at least one period to compare habits.")
    return "\n".join(out + footer())


# --- demo data (synthetic, built in memory) ----------------------------------

def demo_sources(end):
    """Two weeks of made-up sessions so both the report and --compare have data."""
    def lines(week, session):
        stamp = (end - timedelta(days=3 + 7 * week, hours=session)).isoformat()
        for i in range(40):
            call = f"demo-{week}-{session}-{i}"
            repeated = i % 3 == 0 and (week == 1 or i < 21)
            failing = week == 1 and i in (10, 11, 13, 14, 16, 17)
            name, args = "Read", {"file_path": "demo" if repeated else f"demo{i}"}
            output = "x" * (25_000 if i % (7 if week else 19) == 4 else 200)
            if failing:
                name, args = "Bash", {"command": "demo"}
            usage = {"input_tokens": 900, "cache_creation_input_tokens": 3_000,
                     "cache_read_input_tokens": 20_000 + i * (5_000 if week else 1_500),
                     "output_tokens": 350}
            yield json.dumps({"type": "assistant", "timestamp": stamp, "requestId": call,
                              "message": {"id": call, "usage": usage, "content": [
                                  {"type": "tool_use", "id": call, "name": name,
                                   "input": args}]}})
            yield json.dumps({"type": "user", "timestamp": stamp, "message": {"content": [
                {"type": "tool_result", "tool_use_id": call, "content": output,
                 "is_error": failing}]}})

    for week in (0, 1):
        for session in range(3):
            yield (week, session), False, (week, session), lines(week, session)


# --- command line ------------------------------------------------------------

class QuietParser(argparse.ArgumentParser):
    def error(self, message):  # argparse would echo raw arguments, which may hold paths
        option = message.split(":")[0]
        known = option.startswith("argument --") and option[9:] in self._option_string_actions
        self.fail(f"invalid value for {option[9:]}" if known else "invalid arguments")

    def fail(self, fixed_reason):
        self.print_usage(sys.stderr)
        self.exit(2, f"gait: {fixed_reason}. Run with --help to see the options.\n")


def _day(text):
    day = date.fromisoformat(text)
    if not 2000 <= day.year <= 2999:
        raise ValueError("year out of range")
    return day


def _midnight(day):
    return datetime.combine(day, time()).astimezone()


def _period(text):
    first, last = text.split(":")
    start, end = _day(first), _day(last)
    if end < start:
        raise ValueError("period ends before it starts")
    return _midnight(start), _midnight(end + timedelta(days=1))


def _days(text):
    value = int(text)
    if not 1 <= value <= 3650:
        raise ValueError("days out of range")
    return value


def arguments(argv):
    parser = QuietParser(
        prog="gait", allow_abbrev=False,
        description="A local, private checkup of your Claude Code habits.",
        epilog="Exit codes: 0 report shown, 1 no transcripts found, 2 bad arguments, "
               "3 unexpected error.")
    parser.add_argument("--days", type=_days, help="length of the period (default 7)")
    parser.add_argument("--until", type=_day, metavar="YYYY-MM-DD",
                        help="last day of the period (default: now)")
    parser.add_argument("--compare", action="store_true",
                        help="compare the period with the one just before it")
    parser.add_argument("--periods", nargs=2, type=_period, metavar="START:END",
                        help="compare two date ranges, earlier first, e.g. "
                             "2026-01-01:2026-01-07 2026-01-08:2026-01-14")
    parser.add_argument("--config-dir", action="append", metavar="DIR",
                        help="Claude Code config directory (repeatable)")
    parser.add_argument("--demo", action="store_true", help="use made-up data, read no files")
    parser.add_argument("--version", action="version", version=f"gait {__version__}")
    args = parser.parse_args(argv)
    if args.periods:
        if args.compare or args.until or args.days is not None:
            parser.fail("--periods cannot be combined with --days, --until or --compare")
        if args.periods[0][1] > args.periods[1][0]:
            parser.fail("periods must be given earlier first and must not overlap")
    if args.demo and (args.days is not None or args.until or args.periods):
        parser.fail("--demo uses its own dates; only --compare can be added")
    args.days = args.days or 7
    return args


def run(argv=None):
    args = arguments(argv)
    now = datetime.now(timezone.utc)
    end = _midnight(args.until + timedelta(days=1)) if args.until else now
    span = timedelta(days=args.days)
    until = f"ending {args.until.isoformat()}" if args.until else "to now"
    if args.periods:
        windows = args.periods
        labels = [f"{s.date()} to {(e - timedelta(days=1)).date()}" for s, e in windows]
    elif args.compare:
        windows = [(end - 2 * span, end - span), (end - span, end)]
        labels = [f"previous {args.days} days", f"last {args.days} days {until}"]
    else:
        windows = [(end - span, end)]
        labels = [f"Last {args.days} days" + (f" {until}" if args.until else "")]

    notes = ["DEMO: every number below comes from made-up data."] if args.demo else []
    if not args.demo and min(s for s, _ in windows) < now - timedelta(days=RETENTION_DAYS):
        notes.append(f"Claude Code deletes transcripts after {RETENTION_DAYS} days by "
                     "default, so older activity may be missing.")

    parsed = []
    for start, stop in windows:
        stats = new_stats()
        sources = (demo_sources(now) if args.demo
                   else file_sources(config_dirs(args.config_dir), start, stats))
        parsed.append(parse(sources, start, stop, stats))

    if not args.demo and not any(d["stats"]["files"] or d["stats"]["unreadable"]
                                 for d in parsed):
        print("No Claude Code transcripts found for this period.\n"
              "Try --days 30, point --config-dir at your Claude folder, or run --demo.")
        return 1
    if len(parsed) == 2:
        print(comparison(parsed[0], parsed[1], *labels, notes=notes))
    else:
        print(report(parsed[0], labels[0], notes=notes))
    return 0


def main(argv=None):
    if sys.version_info < (3, 11):
        print("gait: Python 3.11 or newer is required.", file=sys.stderr)
        return 2
    try:
        return run(argv)
    except KeyboardInterrupt:
        return 130
    except Exception as error:  # a traceback or message could print paths or transcript text
        frame = error.__traceback__
        while frame.tb_next:
            frame = frame.tb_next
        print(f"gait: unexpected error ({type(error).__name__} at line {frame.tb_lineno}). "
              "Other details are hidden to keep your data private.",
              file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
