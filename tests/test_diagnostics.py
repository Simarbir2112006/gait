"""Every rule has a case that fires and a similar case that must not."""
import unittest

import gait
from tests.synth import END, START, Thread, measured, parsed, titles

CONTEXT, REPEAT = "Review context management", "Review repeated investigation"
RETRY, LARGE = "Break retry loops", "Reduce large tool responses"
AGENTS = "Tighten subagent tasks"
BIG = "x" * gait.LARGE_RESULT


def work(thread, count=40, **kwargs):
    """Ordinary, varied activity."""
    for i in range(count):
        thread.call("Read", {"file_path": f"{thread.name}-{i}"}, **kwargs)
    return thread


class Rules(unittest.TestCase):
    def test_healthy_workflow_has_no_findings(self):
        self.assertEqual(titles(work(Thread(), 60)), [])

    def test_context_accumulation(self):
        self.assertEqual(titles(work(Thread(), 60, context=350_000)), [CONTEXT])

    def test_context_after_resets_does_not_fire(self):
        t = Thread()
        for i in range(60):
            t.call("Read", {"file_path": str(i)}, context=350_000 if i % 10 == 9 else 20_000)
            if i % 10 == 9:
                t.add("system", subtype="compact_boundary")
        self.assertEqual(titles(t), [])

    def test_repeated_identical_reads(self):
        t = work(Thread())
        for _ in range(8):
            t.call("Read", {"file_path": "same"}, output="v1")
        self.assertEqual(titles(t), [REPEAT])
        self.assertEqual(measured(t)["repeats"], 7)

    def assert_not_repeats(self, step):
        t = work(Thread())
        for i in range(8):
            step(t, i)
        self.assertEqual(measured(t)["repeats"], 0)

    def test_read_after_modification(self):
        def step(t, i):
            t.call("Read", {"file_path": "f"}, output="v")
            t.call("Edit", {"file_path": "f", "new_string": str(i)})
        self.assert_not_repeats(step)

    def test_changed_content(self):
        self.assert_not_repeats(lambda t, i: t.call("Read", {"file_path": "f"}, output=str(i)))

    def test_different_line_ranges(self):
        self.assert_not_repeats(
            lambda t, i: t.call("Read", {"file_path": "f", "offset": i * 10, "limit": 10}))

    def test_reread_after_compaction(self):
        def step(t, i):
            t.add("system", subtype="compact_boundary")
            t.call("Read", {"file_path": "f"})
        self.assert_not_repeats(step)

    def test_independent_sessions_and_agents(self):
        threads = [work(Thread(f"s{i}")).call("Read", {"file_path": "shared"}) for i in range(8)]
        self.assertEqual(measured(*threads)["repeats"], 0)

    def test_repeated_failures(self):
        t = work(Thread())
        for i in range(5):
            t.call("Bash", {"command": "make", "description": str(i)}, output="boom", error=True)
            t.call("Bash", {"command": "cat log"}, output=str(i))
        self.assertEqual(titles(t), [RETRY])
        self.assertEqual(measured(t)["retries"], 4)

    def test_rejected_or_cancelled_calls_are_not_failures(self):
        t = work(Thread())
        for text in gait.NOT_RUN * 3:
            t.call("Bash", {"command": "x"}, output=text, error=True)
        self.assertEqual(measured(t)["failed"], 0)

    def test_a_rejected_edit_changes_nothing(self):
        t = work(Thread())
        for _ in range(5):
            t.call("Bash", {"command": "make"}, error=True)
            t.call("Edit", {"file_path": "f"}, output=gait.NOT_RUN[0], error=True)
        self.assertEqual(measured(t)["retries"], 4)

    def test_repeated_shell_searches_are_seen(self):
        for command in ("rg needle", "cd /some/dir && rg needle | head", 'cd "a b" && ls'):
            t = work(Thread())
            for i in range(8):
                t.call("Bash", {"command": command, "description": str(i)})
            self.assertEqual(measured(t)["repeats"], 7, command)

    def test_shell_commands_that_do_more_are_not_searches(self):
        for command in ("rg needle > out", "ls; make", "cat a && make", "cat a\nmake",
                        "cd x && make", "", "cd x &&"):
            t = work(Thread())
            for _ in range(8):
                t.call("Bash", {"command": command})
            self.assertEqual(measured(t)["repeats"], 0, command)

    def test_spilled_output_counts_as_large(self):
        t = work(Thread())
        for i in range(6):
            t.call("Bash", {"command": str(i)}, output=gait.SPILLED + "preview")
        self.assertEqual(titles(t), [LARGE])

    def test_findings_name_the_worst_session(self):
        t = work(Thread())
        for _ in range(8):
            t.call("Read", {"file_path": "same"})
        self.assertIn("session active from", gait.diagnose(measured(t))[0][1])

    def test_error_text_without_error_flag_is_not_a_failure(self):
        t = work(Thread())
        for _ in range(8):
            t.call("Bash", {"command": "grep error log"}, output="ERROR error failed")
        self.assertEqual(measured(t)["failed"], 0)

    def test_edit_or_success_between_attempts_is_not_a_retry(self):
        t = work(Thread())
        for i in range(8):
            t.call("Bash", {"command": "make"}, error=True)
            t.call("Edit", {"file_path": "f", "new_string": str(i)})
        for i in range(8):
            t.call("Bash", {"command": "make2"}, error=i % 2 == 0)
        self.assertEqual(measured(t)["retries"], 0)
        self.assertNotIn(RETRY, titles(t))

    def test_failing_edits_count_as_retries(self):
        t = work(Thread())
        for _ in range(5):
            t.call("Edit", {"file_path": "f"}, error=True)
        self.assertEqual(measured(t)["retries"], 4)

    def test_rare_failures_in_a_long_history_do_not_fire(self):
        t = work(Thread(), 2000)
        for _ in range(8):
            t.call("Bash", {"command": "x"}, error=True)
        self.assertNotIn(RETRY, titles(t))

    def test_large_responses(self):
        t = work(Thread())
        for i in range(6):
            t.call("Bash", {"command": str(i)}, output=BIG)
        self.assertEqual(titles(t), [LARGE])

    def test_one_large_response_is_not_a_pattern(self):
        self.assertEqual(titles(work(Thread()).call("Bash", {"command": "a"}, output=BIG)), [])

    def test_heavy_cross_agent_overlap_fires_and_light_overlap_does_not(self):
        def fleet(shared):
            agents = []
            for n in range(3):
                a = Thread(f"a{n}", sub=True, session="s")
                for i in range(20):
                    a.call("Read", {"file_path": f"c{i}" if i < shared else f"{n}-{i}"})
                agents.append(a)
            return agents
        self.assertEqual(titles(*fleet(10)), [AGENTS])
        self.assertEqual(titles(*fleet(2)), [])

    def test_at_most_three_in_priority_order(self):
        t = work(Thread(), 60, context=350_000)
        for i in range(10):
            t.call("Read", {"file_path": "same"}, context=350_000)
            t.call("Bash", {"command": "x"}, output=BIG, error=True, context=350_000)
        self.assertEqual(titles(t), [RETRY, REPEAT, LARGE])

    def test_insufficient_data_gives_no_recommendations(self):
        t = Thread()
        for _ in range(10):
            t.call("Bash", {"command": "x"}, error=True)
        text = gait.report(parsed(t), "test")
        self.assertIn("Data coverage: Insufficient", text)
        self.assertNotIn("1. ", text)


class Honesty(unittest.TestCase):
    def test_rules_without_a_sample_are_named_not_cleared(self):
        text = gait.report(parsed(work(Thread(), 55)), "test")
        self.assertIn("Not enough data to check: Tighten subagent", text)


class Comparison(unittest.TestCase):
    def test_rates_counts_and_what_changed(self):
        before = work(Thread(), 100)
        for _ in range(21):
            before.call("Read", {"file_path": "same"})
        text = gait.comparison(parsed(before), parsed(work(Thread(), 55)), "a", "b")
        lines = text.splitlines()
        at = lines.index("Repeat reads per 100 reads")
        self.assertIn("before 16.5 (20/121), after 0.0 (0/55)", lines[at + 1])
        at = lines.index("Review repeated investigation")
        self.assertIn("before flagged, after not flagged", lines[at + 1])
        self.assertIn("more than 2x", text)
        self.assertIn("not proof of cause", text)

    def test_before_period_without_a_sample_is_not_called_clear(self):
        after = work(Thread("b"), 60)
        for _ in range(12):
            after.call("Read", {"file_path": "same"})
        before = Thread("a")
        for i in range(60):
            before.call("Bash", {"command": f"run {i}"})
        lines = gait.comparison(parsed(before), parsed(after), "a", "b").splitlines()
        at = lines.index("Review repeated investigation")
        self.assertIn("before not enough data, after flagged", lines[at + 1])

    def test_empty_period_does_not_divide_by_zero(self):
        text = gait.comparison(parsed(), parsed(work(Thread())), "a", "b")
        self.assertIn("Not enough data", text)


if __name__ == "__main__":
    unittest.main()
