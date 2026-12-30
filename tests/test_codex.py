"""Codex rollout files. Record shapes follow openai/codex rust-v0.180.0; all data is made up."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import gait
from tests.synth import END, START


class Rollout:
    """One Codex session file being written."""

    def __init__(self, name="t1", at=END - timedelta(days=1), **meta):
        self.name, self.lines, self.at, self.total = name, [], at, 0
        self.add("session_meta", id=name, session_id=meta.pop("session_id", name),
                 source=meta.pop("source", "cli"), **meta)

    def add(self, type_, ordinal=None, **payload):
        stamp = (self.at + timedelta(seconds=len(self.lines))).isoformat()
        record = {"timestamp": stamp, "type": type_, "payload": payload}
        if ordinal is not None:
            record["ordinal"] = ordinal
        self.lines.append(json.dumps(record))
        return self

    def tokens(self, new=1000, cached=0, output=10, repeat=False):
        """The event older versions write after each request."""
        self.total += 0 if repeat else new + cached + output
        return self.add("event_msg", type="token_count", info={
            "last_token_usage": {"input_tokens": new + cached, "cached_input_tokens": cached,
                                 "output_tokens": output},
            "total_token_usage": {"total_tokens": self.total}})

    def usage(self, response, new=1000, cached=0, output=10):
        return self.add("token_usage_record", response_id=response, usage={
            "input_tokens": new + cached, "cached_input_tokens": cached, "output_tokens": output})

    def call(self, name, args, output="Exit code: 0\nWall time: 1 seconds\nOutput:\nok", id=None):
        id = id or f"{self.name}-{len(self.lines)}"
        self.add("response_item", type="function_call", name=name, call_id=id,
                 arguments=json.dumps(args))
        return self.add("response_item", type="function_call_output", call_id=id, output=output)

    def script(self, output="Script completed\nWall time 1 seconds\nOutput:\n", id=None):
        id = id or f"{self.name}-{len(self.lines)}"
        self.add("response_item", type="custom_tool_call", name="exec", call_id=id, input="js")
        return self.add("response_item", type="custom_tool_call_output", call_id=id,
                        output=[{"type": "input_text", "text": output}])

    def step(self, command, code=0, output="ok", look=False, **extra):
        """One command run inside a script."""
        return self.add("event_msg", type="item_completed", item={
            "type": "CommandExecution", "id": f"{self.name}-i{len(self.lines)}",
            "command": ["/bin/bash", "-lc", command], "cwd": "/p", "source": "agent",
            "parsed_cmd": [{"type": "read" if look else "unknown"}],
            "status": "failed" if code else "completed", "exit_code": code,
            "aggregated_output": output, **extra})


def measured(*rollouts):
    sources = [(i, False, r.name, list(r.lines)) for i, r in enumerate(rollouts)]
    return gait.measure(gait.parse_codex(sources, START, END, gait.new_stats()))


def shell(code, body="boom", wall=1):
    return f"Exit code: {code}\nWall time: {wall} seconds\nOutput:\n{body}"


class Tokens(unittest.TestCase):
    def test_cached_input_is_not_counted_twice(self):
        m = measured(Rollout().tokens(new=100, cached=900, output=5))
        self.assertEqual(m["tokens"], [100, 0, 900, 5])

    def test_repeated_event_is_one_request(self):
        m = measured(Rollout().tokens().tokens(repeat=True).tokens())
        self.assertEqual(m["requests"], 2)

    def test_newer_record_replaces_the_older_event(self):
        for first in ("event", "record"):
            r = Rollout()
            for i in range(3):
                steps = [r.tokens, lambda i=i: r.usage(f"r{i}")]
                for step in steps if first == "event" else reversed(steps):
                    step()
            with self.subTest(first=first):
                self.assertEqual(measured(r)["requests"], 3)

    def test_copied_history_in_a_fork_counts_once(self):
        parent = Rollout("a").tokens().call("shell_command", {"command": "make"}, id="c1")
        fork = Rollout("b", forked_from_id="a")
        fork.lines += parent.lines
        fork.total = parent.total
        fork.tokens(new=50)
        m = measured(parent, fork)
        self.assertEqual((m["requests"], m["calls"], m["sessions"]), (2, 1, 2))

    def test_inherited_ordinals_are_skipped(self):
        child = Rollout("b", parent_thread_id="a", session_id="a",
                        source={"subagent": {"thread_spawn": {}}},
                        subagent_history_start_ordinal=5)
        for ordinal in (0, 4, 5):
            child.add("response_item", ordinal=ordinal, type="function_call",
                      name="shell_command", call_id=f"c{ordinal}", arguments="{}")
        m = measured(child)
        self.assertEqual((m["calls"], m["subagents"], m["sessions"]), (1, 1, 0))


class Habits(unittest.TestCase):
    def test_retry_found_even_though_timings_differ(self):
        r = Rollout()
        for i in range(4):
            r.call("shell_command", {"command": "make"}, shell(2, wall=i))
        m = measured(r)
        self.assertEqual((m["failed"], m["retries"]), (4, 3))

    def test_patch_between_failures_is_not_a_retry(self):
        r = Rollout().call("exec_command", {"cmd": "make"}, "Process exited with code 2\nOutput:\n")
        r.add("response_item", type="custom_tool_call", name="apply_patch", call_id="p", input="x")
        r.add("response_item", type="custom_tool_call_output", call_id="p", output=shell(0))
        r.call("exec_command", {"cmd": "make"}, "Process exited with code 2\nOutput:\n")
        self.assertEqual(measured(r)["retries"], 0)

    def test_repeat_read_until_an_edit_or_compaction(self):
        read = ("shell_command", {"command": "sed -n 1,9p a"})
        self.assertEqual(measured(Rollout().call(*read).call(*read))["repeats"], 1)
        r = Rollout().call(*read).add("compacted", message="").call(*read)
        self.assertEqual(measured(r)["repeats"], 0)

    def test_search_without_a_match_is_not_a_failure(self):
        m = measured(Rollout().call("shell_command", {"command": "rg x"}, shell(1, "")))
        self.assertEqual((m["failed"], m["reads"]), (0, 1))

    def test_rejected_call_is_ignored(self):
        m = measured(Rollout().call("shell_command", {"command": "x"},
                                    "exec command rejected by user"))
        self.assertEqual((m["calls"], m["responses"]), (1, 0))

    def test_steps_inside_scripts_are_seen(self):
        r = Rollout()
        for _ in range(3):
            r.step("make", code=2).step("cat a", look=True).script()
        m = measured(r)
        self.assertEqual((m["retries"], m["repeats"], m["reads"]), (2, 2, 3))
        self.assertEqual((m["responses"], m["returned"]), (6, 3))

    def test_only_what_the_model_received_counts_as_large(self):
        big = "x" * gait.LARGE_RESULT
        m = measured(Rollout().step("make", output=big).script().script("Output:\n" + big))
        self.assertEqual(m["big"], 1)

    def test_script_without_recorded_steps_is_not_judged(self):
        r = Rollout()
        for _ in range(60):
            r.tokens().script()
        self.assertIn("Break retry loops", gait.not_judged(measured(r)))

    def test_step_that_is_also_a_direct_call_counts_once(self):
        r = Rollout()
        r.add("response_item", type="function_call", name="shell_command", call_id="c",
              arguments='{"command": "make"}')
        r.step("make", code=2, id="c")
        r.add("response_item", type="function_call_output", call_id="c", output=shell(2))
        self.assertEqual((measured(r)["calls"], measured(r)["failed"]), (1, 1))

    def test_step_without_a_command_summary(self):
        m = measured(Rollout().step("cat a", parsed_cmd=[]).step("make", parsed_cmd=[]))
        self.assertEqual((m["reads"], m["calls"]), (1, 2))
        unknown = [{"type": "unknown", "cmd": "x"}]
        m = measured(Rollout().step("Get-Content a", parsed_cmd=unknown)
                     .step("make", parsed_cmd=unknown))
        self.assertEqual((m["reads"], m["calls"]), (1, 2))

    def test_commands_typed_by_the_user_are_ignored(self):
        self.assertEqual(measured(Rollout().step("ls", source="user_shell"))["calls"], 0)


SECRET = "SECRET-7f3a"


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        self.day = os.path.join(self.home, "sessions", "2026", "01", "01")
        os.makedirs(self.day)

    def rollout(self):
        now = datetime.now(timezone.utc) - timedelta(hours=2)
        r = Rollout(SECRET, at=now, cwd=SECRET, git={"branch": SECRET})
        for i in range(60):
            r.tokens(new=1000 + i).call("shell_command", {"command": SECRET},
                                        shell(2, SECRET + "x" * 30_000))
            r.step(SECRET, code=1, output=SECRET, cwd=SECRET)
        r.add(SECRET, x=SECRET).add("response_item", type=SECRET, name=SECRET, call_id=SECRET)
        return "\n".join(r.lines) + "\n{" + SECRET

    def write(self, name, data):
        with open(os.path.join(self.day, name), "wb") as handle:
            handle.write(data)

    def run_gait(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = gait.main(["--codex", *(args or ("--config-dir", self.home))])
        return code, out.getvalue()

    def test_report_and_comparison_reveal_nothing(self):
        self.write("rollout-a.jsonl", self.rollout().encode())
        for extra in ((), ("--compare",)):
            code, out = self.run_gait("--config-dir", self.home, *extra)
            self.assertEqual(code, 0, out)
            self.assertIn("Tool: Codex", out)
            self.assertNotIn(SECRET, out)
        self.assertIn("Break retry loops", self.run_gait()[1])

    def test_codex_home_and_missing_folder(self):
        self.write("rollout-a.jsonl", self.rollout().encode())
        with mock.patch.dict(os.environ, {"CODEX_HOME": self.home}):
            self.assertEqual(gait.codex_dirs(), [self.home])
        code, out = self.run_gait("--config-dir", os.path.join(self.home, SECRET))
        self.assertEqual(code, 1)
        self.assertNotIn(SECRET, out)

    def test_compressed_without_support_is_reported(self):
        self.write("rollout-a.jsonl.zst", b"x")
        with mock.patch.object(gait, "zstd", None):
            code, out = self.run_gait()
        self.assertEqual(code, 0)
        self.assertIn("backports.zstd", out)

    @unittest.skipUnless(gait.zstd, "needs Python 3.14 or backports.zstd")
    def test_compressed_sessions(self):
        packed = gait.zstd.compress(self.rollout().encode())
        self.write("rollout-a.jsonl.zst", packed)
        self.assertIn("Break retry loops", self.run_gait()[1])
        self.write("rollout-a.jsonl", self.rollout().encode())  # both forms: count it once
        self.assertRegex(self.run_gait()[1], r"Recorded model requests +60\n")
        self.write("rollout-b.jsonl.zst", packed[:len(packed) // 2])
        self.write("rollout-c.jsonl.zst", b"not zstd")
        code, out = self.run_gait()
        self.assertEqual(code, 0, out)
        self.assertIn("could not be read", out)

    def test_demo_cannot_be_combined(self):
        with self.assertRaises(SystemExit):
            self.run_gait("--demo")


if __name__ == "__main__":
    unittest.main()
