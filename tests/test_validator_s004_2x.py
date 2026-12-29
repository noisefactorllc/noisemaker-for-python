"""S004: a `let` may not assign `null` or `undefined` (2.x validator parity).

The pinned 2.x validator rejects a let whose whole right-hand side is the bare
token `null` or `undefined`, with S004 "Cannot assign null or undefined",
located at that token — never at the `=` or at the `let`, and never deferred to
a later read of the name. That makes it a declaration-time check: it must fire
for a top-level let and for a let inside a `part {}` body that the program
compiles.

Nothing else changes: a clean let of a number, a boolean, a string, or an
effect alias still compiles, at top level and inside a used part.

The canonical JS engine is not vendored in this checkout, so parity with that
source is not re-executed here; these tests pin the contract named above.
Stdlib unittest only.
"""

import unittest

from noisemaker_cpu.dsl.compiler import compile_dsl
from noisemaker_cpu.dsl.error import DslError
from noisemaker_cpu.renderer import _meta

EFFECTS = _meta()["effects"]

BAD_MESSAGE = "Cannot assign null or undefined"


def _compile(source):
    return compile_dsl(source, EFFECTS)


class S004TopLevelTest(unittest.TestCase):
    def test_let_null_at_top_level_is_s004_at_the_value_token(self):
        with self.assertRaises(DslError) as caught:
            _compile("search synth\nlet x = null\nsolid().write(o0)\nrender(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S004")
        self.assertEqual((error.line, error.column), (2, 9))
        self.assertIn(BAD_MESSAGE, str(error))

    def test_let_undefined_at_top_level_is_s004_at_the_value_token(self):
        with self.assertRaises(DslError) as caught:
            _compile("search synth\nlet x = undefined\nsolid().write(o0)\nrender(o0)")
        error = caught.exception
        self.assertEqual(error.code, "S004")
        self.assertEqual((error.line, error.column), (2, 9))
        self.assertIn(BAD_MESSAGE, str(error))

    def test_the_location_follows_the_value_token_not_a_fixed_column(self):
        # `let x=null` puts the token at column 7; a hard-coded 9 would pass
        # only the spaced spelling above.
        with self.assertRaises(DslError) as caught:
            _compile("search synth\nlet x=null\nsolid().write(o0)\nrender(o0)")
        self.assertEqual((caught.exception.code, caught.exception.line, caught.exception.column), ("S004", 2, 7))

    def test_a_null_let_is_refused_even_when_nothing_reads_the_name(self):
        # The check is at declaration, not at the first read that would have
        # resolved it (that is S003 for an unresolvable name).
        with self.assertRaises(DslError) as caught:
            _compile("search synth\nlet x = null\nrender(o0)")
        self.assertEqual(caught.exception.code, "S004")


class S004PartBodyTest(unittest.TestCase):
    def test_let_null_inside_a_used_part_is_s004(self):
        source = "search synth\npart p {\nlet x = null\nsolid().write(o0)\n}\nuse(p)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            _compile(source)
        error = caught.exception
        self.assertEqual(error.code, "S004")
        self.assertEqual((error.line, error.column), (3, 9))
        self.assertIn(BAD_MESSAGE, str(error))

    def test_let_undefined_inside_a_used_part_is_s004(self):
        source = "search synth\npart p {\nlet x = undefined\nsolid().write(o0)\n}\nuse(p)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            _compile(source)
        error = caught.exception
        self.assertEqual(error.code, "S004")
        self.assertEqual((error.line, error.column), (3, 9))
        self.assertIn(BAD_MESSAGE, str(error))

    def test_a_plain_unresolvable_let_in_a_used_part_is_still_s003(self):
        # The new S004 branch must not swallow the neighbouring S003 case.
        source = "search synth\npart p {\nlet x = nowhere\nsolid().write(o0)\n}\nuse(p)\nrender(o0)"
        with self.assertRaises(DslError) as caught:
            _compile(source)
        self.assertEqual((caught.exception.code, caught.exception.line, caught.exception.column), (None, 3, 9))
        self.assertIn("Variable used before assignment", str(caught.exception))


class CleanLetControlTest(unittest.TestCase):
    CONTROLS = (
        "let x = 1",
        "let x = 0",
        "let x = true",
        'let x = "null"',
        "let x = noise",
        "let x = noise()",
    )

    def test_clean_top_level_lets_compile(self):
        for binding in self.CONTROLS:
            with self.subTest(binding=binding):
                program = _compile(f"search synth\n{binding}\nsolid().write(o0)\nrender(o0)")
                self.assertEqual([d for d in program.get("diagnostics", ()) if d.get("code") == "S004"], [])

    def test_clean_lets_inside_a_used_part_compile(self):
        for binding in ("let x = 1", 'let x = "undefined"', "let x = noise()"):
            with self.subTest(binding=binding):
                source = f"search synth\npart p {{\n{binding}\nsolid().write(o0)\n}}\nuse(p)\nrender(o0)"
                program = _compile(source)
                self.assertEqual([d for d in program.get("diagnostics", ()) if d.get("code") == "S004"], [])

    def test_a_let_read_of_a_null_parameter_is_not_s004(self):
        # Only a let's own right-hand side is in scope for S004; a null value
        # passed to an effect parameter keeps whatever behaviour it has today.
        program = _compile("search synth\nnoise(scaleX: null).write(o0)\nrender(o0)")
        self.assertEqual([d for d in program.get("diagnostics", ()) if d.get("code") == "S004"], [])


if __name__ == "__main__":
    unittest.main()
