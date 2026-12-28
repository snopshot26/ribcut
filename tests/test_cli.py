"""Check option conflicts before the CLI reads a model or writes a trial."""

from contextlib import redirect_stdout
import io
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


class CommandLine(unittest.TestCase):
    def test_repeated_options_fail_before_reading_inputs(self):
        cases = (
            ("--face", "plan missing.step --face 5 --fa=15"),
            ("--width", "plan missing.step --face 5 --width 24 --width 24"),
            ("--auto-width", "plan missing.step --face 5 --auto-width --auto-width"),
            ("--search-retained", "plan missing.step --face 5 --search-retained 10 --search-retained=20"),
            ("--face", "generate missing.step out --face 5 --face 15"),
            ("--max-retained", "generate missing.step out --face 5 --max-retained 1 --max-retained=99"),
            ("--apply", "generate missing.step out --face 5 --apply 1 --apply 3"),
            ("--plate", "generate missing.step out --face 5 --plate --plate"),
            ("--confirm", "revise old.step trials new.step out --face 5 --confirm A --confirm B"),
            ("--trial", "apply missing.step trials out --trial 1 --trial 3"),
            ("--bed", "plate trials out --bed 2 2 --bed 220 220"),
            ("--json", "fit trials log.csv --json --json"),
        )
        with tempfile.TemporaryDirectory() as root:
            for option, command in cases:
                with self.subTest(command=command):
                    result = subprocess.run([sys.executable, rc.__file__, *command.split()],
                                            cwd=root, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{option}: may only be specified once", result.stderr)

    def test_repeatable_supports_and_defaults(self):
        args = ("ribcut.py plan in.step --face=5 --keep-box 8 -1 3 9 1 7 "
                "--keep-box -4 -2 0.5 -3 0 1 --deltas=-0.1,0,0.1")
        with patch.object(sys, "argv", args.split()), patch.object(rc, "plan", return_value={}) as plan:
            with redirect_stdout(io.StringIO()):
                rc.main()
        plan.assert_called_once_with("in.step", 5, 24., "-0.1,0,0.1", None, insert=None,
                                     insert_step=None, compensation=None, auto_width=False,
                                     keep_box=[[8, -1, 3, 9, 1, 7], [-4, -2, 0.5, -3, 0, 1]],
                                     search_retained=None)
