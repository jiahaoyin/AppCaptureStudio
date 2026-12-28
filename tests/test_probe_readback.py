"""Exercise the legacy Flutter file mailbox without ADB or a device."""
import json
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from studio.capture import Device


ROW = {"label": "Fresh", "x": 1, "y": 2}
STALE = json.dumps([dict(ROW, label="Old")])


class ProbeReadbackTests(unittest.TestCase):
    def setUp(self):
        self.device = Device.__new__(Device)
        self.device.package = "example.test"
        self.device.probe_dir = None

    def test_slow_mode_extends_both_deadlines_without_changing_the_response_format(self):
        for slow, timeout, interval in ((False, 4, "0.05"), (True, 30, "0.25")):
            self.device._slow_shell = slow
            self.device.adb = Mock(return_value=b"cache\n" + json.dumps([ROW]).encode())
            self.assertEqual(self.device.flutter_labels(), [ROW])
            self.assertEqual(self.device.probe_dir, "cache")
            self.assertEqual(self.device.adb.call_count, 1)
            self.assertEqual(self.device.adb.call_args.kwargs["timeout"], timeout)
            self.assertIn("sleep " + interval, self.device.adb.call_args.args[1])

    def mailbox(self, root, tick):
        # Replace sleep with a deterministic old-probe response at each poll.
        # Only the inner POSIX script runs, inside our temporary directory.
        def shell(method, command, *, timeout):
            *prefix, script = shlex.split(command)
            self.assertEqual((method, prefix), ("shell", ["run-as", "example.test", "sh", "-c"]))
            shim = "sleep() {\n" + tick + "\n}\n"
            return subprocess.check_output(["sh", "-c", shim + script], cwd=root, timeout=3)
        self.device.adb = shell
        return self.device.flutter_labels()

    @unittest.skipUnless(shutil.which("sh"), "POSIX shell required for local mailbox simulation")
    def test_failed_traversal_never_returns_a_previous_success(self):
        with TemporaryDirectory() as temp:
            cache = Path(temp, "cache")
            cache.mkdir()
            (cache / "acs_view.json").write_text(STALE)
            self.device.probe_dir = "cache"
            rows = self.mailbox(temp, "rm -f cache/acs_view.req")
            self.assertEqual(rows, [])
            self.assertFalse((cache / "acs_view.json").exists())

    @unittest.skipUnless(shutil.which("sh"), "POSIX shell required for local mailbox simulation")
    def test_late_reply_is_drained_and_the_next_observation_can_arrive_after_poll_30(self):
        with TemporaryDirectory() as temp:
            for directory in ("cache", "code_cache"):
                path = Path(temp, directory)
                path.mkdir()
                (path / "acs_view.req").touch()
            self.device._slow_shell = True
            rows = self.mailbox(temp, f"""
                if [ "$i" = 1 ]; then
                    printf '%s' '{STALE}' > code_cache/acs_view.json
                    rm -f code_cache/acs_view.req
                elif [ "$i" = 35 ] && [ -f code_cache/acs_view.req ]; then
                    printf '%s' '{json.dumps([ROW])}' > code_cache/acs_view.json
                    rm -f code_cache/acs_view.req
                fi
            """)
            self.assertEqual(rows, [ROW])
            self.assertEqual(self.device.probe_dir, "code_cache")
