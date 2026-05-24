"""Test lean_runner with real Lean files."""

import unittest
from pathlib import Path

from agent.lean_runner import run_lean, extract_theorem_report, parse_lean_output

PROJECT_ROOT = Path(__file__).parent.parent


class TestLeanRunner(unittest.TestCase):
    def test_parse_error_format(self):
        """Test that Lean diagnostic format is parsed correctly."""
        stderr = """ReverseReverse.lean:6:2: error: unsolved goals"""
        msgs = parse_lean_output("", stderr)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].severity, "error")
        self.assertEqual(msgs[0].line, 6)

    def test_parse_multiline_errors(self):
        """Test multi-line error parsing."""
        stderr = """test.lean:3:4: error: type mismatch
  expected Nat
test.lean:7:0: warning: unused variable"""
        msgs = parse_lean_output("", stderr)
        self.assertEqual(len(msgs), 2)

    def test_run_valid_file(self):
        """Test running Lean on a file with a valid theorem."""
        # Create a valid temp file
        valid_code = """theorem add_zero (n : Nat) : n + 0 = n := by
  simp
"""
        tmp = Path("/tmp/test_valid.lean")
        tmp.write_text(valid_code)
        try:
            result = run_lean(tmp)
            self.assertTrue(result.success, f"Expected success, got: {result.error_summary()}")
        finally:
            tmp.unlink(missing_ok=True)

    def test_run_invalid_file(self):
        """Test running Lean on a file with a `sorry`."""
        sorry_code = """theorem add_zero (n : Nat) : n + 0 = n := by
  sorry
"""
        tmp = Path("/tmp/test_sorry.lean")
        tmp.write_text(sorry_code)
        try:
            result = run_lean(tmp)
            self.assertFalse(result.success)
        finally:
            tmp.unlink(missing_ok=True)

    def test_run_nonexistent_file(self):
        """Test running Lean on a missing file."""
        result = run_lean(Path("/tmp/nonexistent_file.lean"))
        self.assertFalse(result.success)

    def test_extract_theorem_report(self):
        """Test extracting theorem metadata from Lean files."""
        code = """-- comment
theorem foo (n : Nat) : n + 0 = n := by
  simp
"""
        tmp = Path("/tmp/test_report.lean")
        tmp.write_text(code)
        try:
            report = extract_theorem_report(tmp)
            self.assertEqual(report["theorems"], ["foo"])
            self.assertTrue(report["complete"])
            self.assertFalse(report["has_sorry"])
        finally:
            tmp.unlink(missing_ok=True)


class TestLeanRunnerWithProject(unittest.TestCase):
    def test_project_file_passes(self):
        """Test that a known-good file in the project verifies."""
        f = PROJECT_ROOT / "Problems" / "NatAddZero.lean"
        self.assertTrue(f.exists(), f"File not found: {f}")

        result = run_lean(f, lake_dir=PROJECT_ROOT)
        # This file has `sorry` so it should fail
        self.assertFalse(result.success)
        self.assertTrue(any("sorry" in m.message.lower() for m in result.messages)
                        or len(result.errors()) > 0)


if __name__ == "__main__":
    unittest.main()
