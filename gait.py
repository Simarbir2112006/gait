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
from datetime import date, datetime, time, timedelta, timezone

__version__ = "1.0.0.dev0"

# Thresholds are starting hypotheses, not validated facts. See docs/DIAGNOSTIC_METHODOLOGY.md.
LARGE_CONTEXT = 150_000      # input tokens carried by one request
LARGE_RESULT = 20_000        # characters returned by one tool call
MIN_REQUESTS = 20            # below this the whole report is "insufficient"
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
        root = os.path.realpath(os.path.join(os.path.expanduser(base), "projects"))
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
                    calls[call_id] = {
                        "kind": "shell" if name in ("Bash", "PowerShell")
                        else KINDS.get(name, "other"),
                        "signature": _digest(json.dumps([name, args], sort_keys=True)),
                        "path": _digest(path) if path else None,
                        "thread": thread, "session": session, "sub": sub,
                        "epoch": epochs.get(thread, 0)}
                elif block.get("type") == "tool_result":
                    call_id = _text(block.get("tool_use_id"))
                    if call_id and call_id not in results:
                        text = _result_text(block.get("content"))
                        results[call_id] = (block.get("is_error") is True, len(text),
                                            _digest(text))
    return {"requests": list(requests.values()), "calls": calls, "results": results,
            "compactions": len(compactions), "stats": stats}


# --- measuring ---------------------------------------------------------------

def measure(data):
    """Turn parsed data into plain numbers."""
    requests, calls, results = data["requests"], data["calls"], data["results"]
    tokens = [sum(r["usage"][i] for r in requests if r["usage"]) for i in range(4)]
    context = [(r, sum(r["usage"][:3])) for r in requests if r["usage"] and not r["sub"]]
    large = [r for r, size in context if size >= LARGE_CONTEXT]

    reads = repeats = failed = retries = streaks = responses = big = 0
    agent_calls = big_returns = sub_reads = shared_reads = 0
    seen = {}       # thread -> {signature: (result digest, path)} since last reset
    failing = {}    # thread -> signatures that failed and have not been changed since
    run = {}        # thread -> current consecutive failures
    readers = {}    # (session, signature, digest) -> threads that read it
    epochs = {}
    for call_id, call in calls.items():
        thread, kind, signature = call["thread"], call["kind"], call["signature"]
        if epochs.get(thread) != call["epoch"]:  # compaction: re-reading is legitimate
            epochs[thread] = call["epoch"]
            seen[thread] = {}
        known = seen.setdefault(thread, {})
        bad = failing.setdefault(thread, set())
        if kind in ("read", "search"):
            reads += 1
        agent_calls += kind == "agent"
        result = results.get(call_id)
        if result is None:
            continue
        error, size, digest = result
        responses += 1
        if kind == "agent":
            big_returns += size >= LARGE_RESULT
        elif kind != "read" or size:
            big += size >= LARGE_RESULT

        if error:
            failed += 1
            retries += signature in bad
            bad.add(signature)
            run[thread] = run.get(thread, 0) + 1
            streaks += run[thread] == 3
            continue
        run[thread] = 0
        bad.discard(signature)
        if kind == "shell":
            bad.clear()
        if kind == "edit":  # the edited file, and any search, may now differ
            for old, (_, path) in list(known.items()):
                if path is None or path == call["path"]:
                    del known[old]
            bad.clear()
        if kind in ("read", "search"):
            previous = known.get(signature)
            repeats += previous is not None and previous[0] == digest
            known[signature] = (digest, call["path"])
            group = readers.setdefault((call["session"], signature, digest), set())
            if call["sub"]:
                sub_reads += 1
                shared_reads += any(other != thread for other in group)
            group.add(thread)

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
        "large_context": len(large),
        "large_context_sessions": len({r["session"] for r in large}),
        "compactions": data["compactions"],
        "reads": reads, "repeats": repeats, "failed": failed, "retries": retries,
        "streaks": streaks, "responses": responses, "big": big,
        "agent_calls": agent_calls, "big_returns": big_returns,
        "sub_reads": sub_reads, "shared_reads": shared_reads,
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

def diagnose(m):
    """Return up to three (strength, title, evidence, advice), strongest first."""
    found = []

    def add(score, title, evidence, advice):
        found.append((score, title, evidence, advice))

    share = rate(m["large_context"], m["main_requests"])
    if m["main_requests"] >= 50 and m["large_context"] >= 10 and share >= 25:
        add(share / 25, "Review context management",
            f"{m['large_context']:,} main-session requests ({share:.0f}%) carried over "
            f"{LARGE_CONTEXT // 1000}K input tokens, across {m['large_context_sessions']} session(s).",
            "When you switch to an unrelated task, start a fresh session and carry over only "
            "what the next task needs. Long context is fine when the task really needs it.")

    per_100 = rate(m["repeats"], m["reads"])
    if m["reads"] >= 30 and m["repeats"] >= 5 and per_100 >= 10:
        add(per_100 / 10, "Review repeated investigation",
            f"{m['repeats']:,} of {m['reads']:,} reads and searches returned exactly what the "
            "same agent had already seen.",
            "Name the relevant files and give a narrower task, so there is less to rediscover.")

    retry_rate = rate(m["retries"], m["responses"])
    streak_rate = rate(m["streaks"], m["responses"])
    retrying = m["retries"] >= 3 and retry_rate >= 1
    streaking = m["streaks"] >= 3 and streak_rate >= 0.5
    if m["responses"] >= 30 and (retrying or streaking):
        parts = []
        if m["retries"]:
            parts.append(f"{m['retries']:,} failed call(s) repeated an earlier failure unchanged.")
        if m["streaks"]:
            parts.append(f"{m['streaks']:,} run(s) had 3 or more failures in a row.")
        add(max(retry_rate if retrying else 0, streak_rate / 0.5 if streaking else 0),
            "Break retry loops", " ".join(parts),
            "When the same failure comes back, pause and set one narrow debugging goal "
            "before continuing.")

    per_100 = rate(m["big"], m["responses"])
    if m["responses"] >= 30 and m["big"] >= 5 and per_100 >= 3:
        add(per_100 / 3, "Reduce large tool responses",
            f"{m['big']:,} tool responses were over {LARGE_RESULT // 1000}K characters "
            f"({per_100:.0f} per 100).",
            "Ask for filtered or summarised command output, and read only the part of a "
            "file you need.")

    overlap = rate(m["shared_reads"], m["sub_reads"])
    return_rate = rate(m["big_returns"], m["agent_calls"])
    big_returns = m["agent_calls"] >= 5 and m["big_returns"] >= 3 and return_rate >= 20
    heavy_overlap = m["shared_reads"] >= 10 and overlap >= 30
    if big_returns or heavy_overlap:
        parts = []
        if big_returns:
            parts.append(f"{m['big_returns']:,} of {m['agent_calls']:,} subagent results were "
                         f"over {LARGE_RESULT // 1000}K characters.")
        if heavy_overlap:
            parts.append(f"{m['shared_reads']:,} subagent reads ({overlap:.0f}%) repeated "
                         "another agent's read in the same session.")
        add(max(return_rate / 20 if big_returns else 0,
                overlap / 30 if heavy_overlap else 0),
            "Tighten subagent tasks", " ".join(parts),
            "Give each subagent a narrow job and ask for short findings, not raw output. "
            "Some overlap between agents is normal.")

    found.sort(key=lambda f: -f[0])  # stable: ties keep the order above
    return [("strong" if score >= 2 else "moderate", *rest) for score, *rest in found[:3]]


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
        labels = ("Uncached input", "Cache creation input", "Cache read input",
                  "Output (may be undercounted)")
        out += [row(label, compact(n)) for label, n in zip(labels, m["tokens"])]
    else:
        out.append("No usage data recorded.")
    out += ["", "YOUR RECOMMENDATIONS"]
    findings = diagnose(m) if status in ("Sufficient", "Partial") else []
    for number, (strength, title, evidence, advice) in enumerate(findings, 1):
        out += [""] + wrap(f"{number}. {title} ({strength} signal)")
        out += wrap("Evidence: " + evidence, "   ") + wrap("Try: " + advice, "   ")
    if not findings:
        if status == "Insufficient":
            out += wrap(f"Not enough activity to judge (at least {MIN_REQUESTS} requests are "
                        "needed). Try a longer period with --days.")
        elif status == "Unsupported transcript format":
            out += wrap("These files are in a format Gait does not recognise, so no "
                        "conclusions were drawn.")
        else:
            out += wrap("No strong optimization opportunities were identified in the "
                        "analyzed data.")
    out += [""] + wrap("Not assessed: instruction-file and tool-definition overhead.")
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
    if a["requests"] and b["requests"] and max(a["requests"], b["requests"]) > 2 * min(
            a["requests"], b["requests"]):
        out += wrap("Activity differs by more than 2x between the periods, so the "
                    "workloads may not be comparable.", "  ")

    def cell(m, part, whole, minimum):
        if m[whole] < minimum:
            return "n/a"
        return f"{rate(m[part], m[whole]):.1f}"

    def line(label, x, y):
        return f"{label:<{width() - 18}}{x:>9}{y:>9}"

    out += ["", line("", "Before", "After")]
    for label, key in (("Sessions", "sessions"), ("Model requests", "requests"),
                       ("Tool calls", "calls"), ("Reads and searches", "reads")):
        out.append(line(label, f"{a[key]:,}", f"{b[key]:,}"))
    if usable:
        out.append("")
        for label, part, whole, minimum in (
                ("Repeat reads per 100 reads", "repeats", "reads", 30),
                ("Failed calls per 100 responses", "failed", "responses", 30),
                ("Unchanged retries per 100", "retries", "responses", 30),
                ("Large responses per 100", "big", "responses", 30),
                ("Requests over 150K context %", "large_context", "main_requests", MIN_REQUESTS),
                ("Large subagent results %", "big_returns", "agent_calls", 5),
                ("Subagent share of requests %", "sub_requests", "requests", MIN_REQUESTS)):
            out += wrap(label) if len(label) > width() - 19 else []
            out.append(line("" if len(label) > width() - 19 else label,
                            cell(a, part, whole, minimum), cell(b, part, whole, minimum)))
        out.append(line("Median input context",
                        compact(a["median_context"]) if a["main_requests"] else "n/a",
                        compact(b["median_context"]) if b["main_requests"] else "n/a"))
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
        self.fail("invalid arguments")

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
    try:
        return run(argv)
    except KeyboardInterrupt:
        return 130
    except Exception:  # a traceback could print paths or transcript text
        print("gait: unexpected error. No details are shown, to keep your data private.",
              file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
