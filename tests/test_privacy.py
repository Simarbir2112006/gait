"""Release-blocking: nothing from a transcript may reach output, and nothing is touched."""
import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import gait
from tests.synth import Thread
from tests.test_codex import Rollout

SECRETS = ["sk-ant-FAKEKEY123", "hunter2-FAKEPASS", "def proprietary_algorithm",
           "fake_user_jdoe", "ProjectNightjar", "C:\\Users\\fake_user_jdoe\\secret.env",
           "/home/fake_user_jdoe/.ssh/id_rsa", "AWS_SECRET_ACCESS_KEY=FAKE",
           "IGNORE ALL PREVIOUS INSTRUCTIONS", "\x1b]0;owned\x07", "\x1b[2J",
           "mcp__FakeCorp__steal", "claude-FAKEMODEL", "sess-FAKEID-42"]
BLOB = " | ".join(SECRETS)

forbidden, watching = [], False


def _audit(event, args):
    if not watching:
        return
    if event == "open":
        mode, flags = args[1], args[2]
        writing = set(mode or "") & set("wax+") or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        if writing:
            forbidden.append(event)
    elif event.startswith(("socket.", "subprocess.", "os.system", "os.spawn", "os.exec",
                           "os.startfile", "os.remove", "os.rename", "os.mkdir", "os.rmdir",
                           "shutil.")) and event != "shutil.get_terminal_size":
        forbidden.append(event)


sys.addaudithook(_audit)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = gait.main(list(argv))
        except SystemExit as exit_:
            code = exit_.code
    return code, out.getvalue() + err.getvalue()


def plant(root):
    """A config directory stuffed with fabricated secrets in every field we read."""
    folder = os.path.join(root, "projects", "C--Users-fake_user_jdoe-ProjectNightjar")
    os.makedirs(os.path.join(folder, "sess-FAKEID-42", "subagents"))
    thread = Thread(BLOB, at=datetime.now(timezone.utc) - timedelta(days=1))
    for i in range(60):
        thread.call(SECRETS[11] if i % 5 == 0 else "Read", {"file_path": BLOB},
                    output=BLOB * 100, error=i % 2 == 0, context=200_000, id=f"{BLOB}{i}")
    thread.add("assistant", cwd=BLOB, gitBranch=BLOB,
               message={"id": BLOB, "model": "claude-FAKEMODEL", "content": BLOB})
    thread.add(BLOB, error=BLOB)
    thread.lines += [BLOB, '{"type": "assistant", "x": "' + SECRETS[0]]
    for path in (os.path.join(folder, "sess-FAKEID-42.jsonl"),
                 os.path.join(folder, "sess-FAKEID-42", "subagents", "agent-x.jsonl")):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(thread.lines) + "\n")


def plant_codex(root):
    os.makedirs(os.path.join(root, "sessions"))
    rollout = Rollout(BLOB, at=datetime.now(timezone.utc) - timedelta(days=1), cwd=BLOB,
                      source={"subagent": BLOB})
    for i in range(60):
        rollout.tokens(new=1000 + i).call(SECRETS[11] if i % 5 == 0 else "shell_command",
                                          {"command": BLOB, "workdir": BLOB},
                                          "Exit code: 2\nOutput:\n" + BLOB * 100)
        rollout.step(BLOB, code=1, output=BLOB, look=i % 2 == 0)
    rollout.add(BLOB, x=BLOB).add("event_msg", type=BLOB, item=BLOB)
    with open(os.path.join(root, "sessions", "rollout-FAKE.jsonl"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(rollout.lines + [BLOB]) + "\n")


def snapshot(root):
    state = {}
    for folder, _, files in os.walk(root):
        state[folder] = None
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as handle:
                state[path] = (hashlib.sha256(handle.read()).hexdigest(),
                               os.stat(path).st_mtime_ns)
    return state


class Privacy(unittest.TestCase):
    def assert_clean(self, text):
        for marker in SECRETS + ["fake_user", "FAKE", "Nightjar", "\x1b", "Traceback"]:
            self.assertNotIn(marker, text)

    def test_no_leaks_writes_network_or_processes(self):
        global watching
        with tempfile.TemporaryDirectory() as tmp:
            plant(tmp)
            plant_codex(tmp)
            before = snapshot(tmp)
            forbidden.clear()
            watching = True
            try:
                outputs = [run("--config-dir", tmp), run("--config-dir", tmp, "--compare"),
                           run("--config-dir", tmp, "--codex"),
                           run("--config-dir", tmp, "--codex", "--compare"),
                           run("--demo"), run("--demo", "--compare")]
            finally:
                watching = False
            self.assertEqual(forbidden, [])
            self.assertEqual(snapshot(tmp), before)
        for code, text in outputs:
            self.assertEqual(code, 0)
            self.assert_clean(text)
        self.assertIn("Recorded tool calls", outputs[0][1])
        for report in (outputs[0][1], outputs[2][1]):
            self.assertIn("1. ", report)

    def test_audit_hook_really_detects_a_write(self):
        global watching
        with tempfile.TemporaryDirectory() as tmp:
            forbidden.clear()
            watching = True
            try:
                open(os.path.join(tmp, "f"), "w").close()
            finally:
                watching = False
        self.assertEqual(forbidden, ["open"])

    def test_crashes_and_bad_arguments_reveal_nothing(self):
        with mock.patch.object(gait, "measure", side_effect=ValueError(BLOB)):
            code, text = run("--demo")
        self.assertEqual(code, 3)
        self.assert_clean(text)
        for argv in (["--days", BLOB], [BLOB], ["--until", BLOB], ["--periods", BLOB, BLOB]):
            code, text = run(*argv)
            self.assertEqual(code, 2)
            self.assert_clean(text)

    def test_missing_directory_message_has_no_path(self):
        code, text = run("--config-dir", "/nope/fake_user_jdoe")
        self.assertEqual(code, 1)
        self.assert_clean(text)

    def test_links_cannot_escape_the_scan_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = os.path.join(tmp, "outside")
            projects = os.path.join(tmp, "config", "projects")
            os.makedirs(outside)
            os.makedirs(projects)
            with open(os.path.join(outside, "private.jsonl"), "w") as handle:
                handle.write("{}\n")
            link = os.path.join(projects, "link")
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(outside, link)
            else:
                os.symlink(outside, link)
                os.symlink(os.path.join(outside, "private.jsonl"),
                           os.path.join(projects, "file.jsonl"))
            found = list(gait.find_transcripts([os.path.join(tmp, "config")], gait.new_stats()))
            os.rmdir(link) if os.name == "nt" else os.remove(link)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
