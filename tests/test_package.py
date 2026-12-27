"""The places that state the version of the package agree."""

from __future__ import annotations

import re
import unittest
from contextlib import redirect_stdout
from importlib import metadata
from io import StringIO
from pathlib import Path

import investlab
from investlab.cli import main

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


class VersionTests(unittest.TestCase):
    def test_the_package_states_the_version_of_the_code(self) -> None:
        self.assertEqual(metadata.version("energy-investment-lab"), investlab.__version__)

    def test_the_last_release_in_the_changelog_is_the_version_of_the_code(self) -> None:
        text = CHANGELOG.read_text(encoding="utf-8")
        releases = re.findall(r"^## \[(\d[^\]]*)\] - \d{4}-\d{2}-\d{2}$", text, re.MULTILINE)
        self.assertEqual(releases[:1], [investlab.__version__])

    def test_the_command_says_the_version_of_the_code(self) -> None:
        output = StringIO()
        with self.assertRaises(SystemExit) as stopped, redirect_stdout(output):
            main(["--version"])
        self.assertEqual(stopped.exception.code, 0)
        self.assertEqual(output.getvalue(), f"investlab {investlab.__version__}\n")


if __name__ == "__main__":
    unittest.main()
