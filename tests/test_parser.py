import json
import os
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

import gait
from tests.synth import END, START, Thread, measured, parsed


class Parsing(unittest.TestCase):
    def test_streaming_snapshots_count_once_with_fullest_usage(self):
        t = Thread()
        for output in (1, 50, 50):
            t.request(context=100, output=output, id="m1")
        m = measured(t)
        self.assertEqual((m["requests"], m["tokens"]), (1, [100, 0, 0, 50]))

    def test_tool_blocks_from_every_snapshot_are_kept(self):
        t = Thread()
        for i in (1, 2):
            t.request(id="m1", content=[{"type": "tool_use", "id": f"c{i}", "name": "Read",
                                         "input": {"file_path": str(i)}}])
        self.assertEqual((measured(t)["requests"], measured(t)["calls"]), (1, 2))

    def test_fork_or_resume_copies_are_not_counted_twice(self):
        original = Thread("s1").call("Read", {"file_path": "a"}, id="c1")
        fork = Thread("s2")
        fork.lines = original.lines * 2
        m = measured(original, fork)
        self.assertEqual((m["requests"], m["calls"], m["sessions"]), (1, 1, 1))

    def test_same_message_id_with_different_request_is_two_requests(self):
        t = Thread().request(id="m")
        record = json.loads(t.lines[0])
        record["requestId"] = "other"
        t.lines.append(json.dumps(record))
        self.assertEqual(measured(t)["requests"], 2)

    def test_snapshots_without_request_id_count_once(self):
        t = Thread()
        for _ in range(3):
            t.add("assistant", sessionId="s", message={"id": "m", "usage": {
                "input_tokens": 100, "output_tokens": 5}})
        self.assertEqual((measured(t)["requests"], measured(t)["tokens"][0]), (1, 100))

    def test_request_straddling_the_window_start_is_not_counted_twice(self):
        t = Thread(at=START - timedelta(seconds=2)).request(id="m").request(id="m")
        self.assertEqual(measured(t)["requests"], 0)

    def test_subagents_and_parent_summary_not_double_counted(self):
        main = Thread("s1").call("Agent", {"prompt": "x"})
        main.add("user", toolUseResult={"totalTokens": 999999, "usage": {"input_tokens": 9}},
                 message={"content": []})
        subs = [Thread(f"a{i}", sub=True, session="s1").request(context=5) for i in (1, 2)]
        m = measured(main, *subs)
        self.assertEqual((m["sessions"], m["subagents"], m["requests"]), (1, 2, 3))
        self.assertEqual(m["tokens"][0], 1010)

    def test_replayed_sidechain_copy_is_attributed_to_main(self):
        main = Thread("s1").request(id="m")
        sub = Thread("a", sub=True, session="s1")
        sub.lines = list(main.lines)
        self.assertEqual(measured(sub, main)["sub_requests"], 0)

    def test_usage_categories_and_nested_cache_creation(self):
        t = Thread().add("assistant", message={"id": "m", "usage": {
            "input_tokens": 1, "cache_read_input_tokens": 3, "output_tokens": 4,
            "cache_creation": {"ephemeral_5m_input_tokens": 2,
                               "ephemeral_1h_input_tokens": 5}}})
        self.assertEqual(measured(t)["tokens"], [1, 7, 3, 4])

    def test_missing_usage_is_flagged_not_zeroed(self):
        t = Thread().request(usage=False)
        m = measured(t)
        self.assertEqual((m["requests"], m["no_usage"], m["main_requests"]), (1, 1, 0))

    def test_date_range_and_z_suffix(self):
        t = Thread()
        for stamp in ("2026-01-01T00:00:00Z", "2026-06-14T00:00:00Z", "2026-06-20T00:00:00Z"):
            t.add("assistant", timestamp=stamp, message={"id": stamp})
        self.assertEqual(measured(t)["requests"], 1)

    def test_hostile_and_broken_records(self):
        t = Thread()
        t.lines = ['{"type": "assist', "[1, 2]", "null", "[" * 100_000, "",
                   '{"type": "brand-new"}', '{"type": "mode"}',
                   '{"type": "assistant", "timestamp": 5}',
                   '{"type": "assistant", "timestamp": "2026-06-14T00:00:00Z", "message": '
                   '{"id": ["x"], "usage": {"input_tokens": -1, "output_tokens": 1e999}, '
                   '"content": [null, {"type": "tool_use", "id": 7, "input": "no"}]}}',
                   '{"type": "user", "timestamp": "2026-06-14T00:00:00Z", "message": '
                   '{"content": "héllo \\ud800"}}']
        data = parsed(t)
        stats = data["stats"]
        self.assertEqual((stats["malformed"], stats["unsupported"], stats["undated"]), (4, 1, 1))
        self.assertEqual(data["calls"], {})

    def test_unknown_format_is_reported(self):
        t = Thread()
        t.lines = ['{"kind": "v99"}'] * 30
        data = parsed(t)
        self.assertEqual(gait.quality(gait.measure(data), data["stats"])[0],
                         "Unsupported transcript format")


class Reading(unittest.TestCase):
    def test_read_error_mid_file_is_counted_not_fatal(self):
        handle = mock.Mock()
        handle.readline.side_effect = ["a\n", OSError("locked")]
        stats = gait.new_stats()
        self.assertEqual((list(gait._lines(handle, stats)), stats["unreadable"]), (["a\n"], 1))


class Discovery(unittest.TestCase):
    def test_precedence_and_defaults(self):
        env = {"CLAUDE_CONFIG_DIR": "one,two"}
        self.assertEqual(gait.config_dirs(["x"], env), ["x"])
        self.assertEqual(gait.config_dirs(None, env), ["one", "two"])
        self.assertEqual(gait.config_dirs(None, {})[0], os.path.join("~", ".claude"))

    def test_finds_main_and_subagent_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            keep = ["p/s1.jsonl", "p/s1/subagents/agent-a.jsonl",
                    "p/s1/subagents/workflows/wf_1/agent-b.jsonl"]
            skip = ["p/s1/subagents/workflows/wf_1/journal.jsonl", "p/s1/tool-results/x.jsonl",
                    "p/s2.orphaned-1-a.jsonl", "p/s2.jsonl.superseded-1", "p/notes.txt"]
            for name in keep + skip:
                path = os.path.join(tmp, "projects", *name.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("\ufeff{}\n")
            sources = []
            for number, sub, session, lines in gait.file_sources([tmp], START, gait.new_stats()):
                sources.append((sub, session, len([x for x in lines if x == "{}\n"])))
        self.assertEqual(sorted(sources), [(False, ("p", "s1"), 1), (True, ("p", "s1"), 1),
                                           (True, ("p", "s1"), 1)])

    def test_projects_folder_can_be_named_directly(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "projects", "p"))
            open(os.path.join(tmp, "projects", "p", "s.jsonl"), "w").close()
            found = gait.find_transcripts([os.path.join(tmp, "projects")], gait.new_stats())
            self.assertEqual(len(list(found)), 1)

    def test_oversized_line_is_skipped_and_counted(self):
        stats = gait.new_stats()
        import io
        with mock.patch.object(gait, "MAX_LINE", 10):
            lines = list(gait._lines(io.StringIO("a" * 35 + "\nshort\n"), stats))
        self.assertEqual((lines, stats["oversized"]), (["short\n"], 1))


if __name__ == "__main__":
    unittest.main()
