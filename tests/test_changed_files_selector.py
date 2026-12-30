"""The scripts/test changed-files selector and its dotless-basename branch.

The selector in scripts/test runs only the tests that exercise the paths the
supervisor passes in NM_CHANGED_FILES. Its basename matching must not turn an
extensionless basename such as `test` (the path scripts/test itself) into a
token that matches every test file.

These cases need a temporary tree and a chdir, so they were written against
pytest's `tmp_path`/`monkeypatch` fixtures — which meant
`python3 -m unittest tests/test_changed_files_selector.py` collected nothing
and reported a vacuous pass. They are now `unittest.TestCase` methods with a
minimal inline chdir fixture, so the documented stdlib command really runs
them.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).parents[1]

sys.path.insert(0, os.path.join(str(REPO), "src"))


def _selector_code() -> str:
    text = (REPO / "scripts" / "test").read_text(encoding="utf-8")
    match = re.search(r"<<-'PY'\n(.*?)\n\s*PY", text, re.S)
    assert match, "scripts/test must embed the selector heredoc"
    return textwrap.dedent(match.group(1))


def _run_selection(changed: str, repo_root: Path) -> list[str]:
    code = _selector_code()
    out = io.StringIO()
    argv = sys.argv
    stdout = sys.stdout
    sys.argv = ["select_tests", changed]
    sys.stdout = out
    try:
        with contextlib.chdir(repo_root):
            exec(code, {"pathlib": Path, "sys": sys})
    finally:
        sys.stdout = stdout
        sys.argv = argv
    return [os.path.normpath(entry) for entry in out.getvalue().strip().split(" ") if entry]


class ChangedFilesSelectorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tests").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name: str, text: str) -> None:
        (self.root / "tests" / name).write_text(text, encoding="utf-8")

    def test_dotless_basename_does_not_match_test_files(self):
        # The file text contains the bare word "test"; the old basename
        # matching selected every such file for the dotless changed path.
        self._write("test_word.py", "this file names the word test\n")
        self._write("test_other.py", "no matching tokens here\n")

        self.assertEqual(_run_selection("scripts/test", self.root), [])

    def test_dotless_basename_does_not_match_a_bare_slash_free_token(self):
        # ".py" is the other extensionless-ish token shape; a test file whose
        # text mentions "py" must not be pulled in by it either.
        self._write("test_py.py", "mentions py and .py freely\n")
        self.assertEqual(_run_selection("scripts/test", self.root), [])

    def test_dotted_paths_still_select_their_covering_tests(self):
        self._write("test_kernel.py", "covers kernel/render.py behavior\n")
        self._write("test_unrelated.py", "unrelated\n")

        self.assertEqual(
            _run_selection("kernel/render.py", self.root),
            [os.path.normpath("tests/test_kernel.py")],
        )

    def test_changed_test_file_runs_itself_without_over_selecting(self):
        self._write("test_kernel.py", "covers kernel/render.py behavior\n")
        self._write("test_unrelated.py", "unrelated\n")

        self.assertEqual(
            _run_selection("tests/test_unrelated.py", self.root),
            [os.path.normpath("tests/test_unrelated.py")],
        )

    def test_multiple_changed_paths_keep_first_seen_order(self):
        self._write("test_alpha.py", "touches alpha/mod.py\n")
        self._write("test_beta.py", "touches beta/mod.py\n")

        selected = _run_selection("alpha/mod.py\nbeta/mod.py", self.root)
        self.assertEqual(
            selected,
            [os.path.normpath("tests/test_alpha.py"), os.path.normpath("tests/test_beta.py")],
        )

    def test_no_matching_test_selects_nothing(self):
        self._write("test_alpha.py", "touches alpha/mod.py\n")
        self.assertEqual(_run_selection("gamma/other.py", self.root), [])

    def test_selector_picks_up_a_changed_test_file_by_name_only(self):
        # An unrelated file whose *name* collides with the changed stem must
        # not be selected; the path prefix decides.
        self._write("test_alpha.py", "nothing relevant\n")
        self._write("test_alpha_extra.py", "nothing relevant\n")
        self.assertEqual(
            _run_selection("tests/test_alpha.py", self.root),
            [os.path.normpath("tests/test_alpha.py")],
        )

    def test_bundle_kernel_basename_matches_both_its_identifier_forms(self):
        # A kernel lives at kernels/python/<a>__<b>__<c>.py but the runtime
        # refers to it as <a>/<b>/<c>; the selector expands the doubled
        # underscores so either spelling in a test file selects it.
        self._write("test_identifier.py", "kernels/python/filter__blur__blurH.py\n")
        self._write("test_path_form.py", "the filter/blur/blurH kernel\n")
        self._write("test_unrelated.py", "nothing relevant\n")

        self.assertEqual(
            _run_selection("kernels/python/filter__blur__blurH.py", self.root),
            [os.path.normpath("tests/test_identifier.py"), os.path.normpath("tests/test_path_form.py")],
        )

    def test_trailing_slash_on_a_dotted_path_still_matches_its_stem(self):
        # A directory-style changed entry ("<path>/") normalizes to the file
        # path, so its basename and stem still select the covering test.
        self._write("test_kernel.py", "covers kernel/render.py behavior\n")
        self._write("test_unrelated.py", "unrelated\n")

        self.assertEqual(
            _run_selection("kernel/render.py/", self.root),
            [os.path.normpath("tests/test_kernel.py")],
        )

    def test_directory_only_change_selects_no_stem_by_itself(self):
        # An extensionless entry expands no stem, so its own text is the only
        # token; a test that never names the directory is not selected.
        self._write("test_alpha.py", "touches alpha/mod.py\n")
        self._write("test_unrelated.py", "nothing relevant\n")

        self.assertEqual(_run_selection("gamma/", self.root), [])


if __name__ == "__main__":
    unittest.main()
