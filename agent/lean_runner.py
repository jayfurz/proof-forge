"""
lean_runner.py — Run Lean 4 on a .lean file and capture structured diagnostics.
"""

import subprocess
import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

LEAN_BIN = Path.home() / ".local/bin/lean"


@dataclass
class LeanMessage:
    """A single Lean diagnostic message."""
    file: str
    line: int
    col: int
    end_line: int
    end_col: int
    severity: str  # "error" | "warning" | "info"
    message: str
    code: Optional[str] = None

    def is_error(self) -> bool:
        return self.severity == "error"


@dataclass
class LeanResult:
    """Result of running Lean on a file."""
    success: bool
    exit_code: int
    messages: list[LeanMessage] = field(default_factory=list)
    raw_stderr: str = ""
    raw_stdout: str = ""
    duration_ms: float = 0.0

    def errors(self) -> list[LeanMessage]:
        return [m for m in self.messages if m.is_error()]

    def error_summary(self) -> str:
        """Human-readable error summary."""
        errs = self.errors()
        if not errs:
            return "No errors."
        lines = []
        for e in errs:
            lines.append(f"{e.file}:{e.line}:{e.col}: {e.severity}: {e.message}")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["messages"] = [asdict(m) for m in self.messages]
        return d


def parse_lean_output(stdout: str, stderr: str) -> list[LeanMessage]:
    """
    Parse Lean diagnostic output into structured messages.
    Lean 4 outputs diagnostics in a structured text format:
    <file>:<line>:<col>: severity: message
    """
    messages = []
    # Lean 4 diagnostic format: file:line:col: severity: message
    # Also handles multi-line messages
    pattern = re.compile(
        r"^(.+?):(\d+):(\d+):\s+(error|warning|info):\s+(.+)$",
        re.MULTILINE,
    )

    for match in pattern.finditer(stderr):
        messages.append(
            LeanMessage(
                file=match.group(1),
                line=int(match.group(2)),
                col=int(match.group(3)),
                end_line=int(match.group(2)),
                end_col=int(match.group(3)) + 1,
                severity=match.group(4),
                message=match.group(5).strip(),
            )
        )

    # Also check stdout for diagnostics sometimes
    for match in pattern.finditer(stdout):
        messages.append(
            LeanMessage(
                file=match.group(1),
                line=int(match.group(2)),
                col=int(match.group(3)),
                end_line=int(match.group(2)),
                end_col=int(match.group(3)) + 1,
                severity=match.group(4),
                message=match.group(5).strip(),
            )
        )

    return messages


def run_lean(filepath: Path, lake_dir: Optional[Path] = None) -> LeanResult:
    """
    Run Lean on a single .lean file.

    Args:
        filepath: Path to the .lean file to check.
        lake_dir: Optional Lake project directory for dependency resolution.

    Returns:
        LeanResult with success status, exit code, and parsed messages.
    """
    import time

    if not filepath.exists():
        return LeanResult(
            success=False,
            exit_code=-1,
            messages=[LeanMessage(
                file=str(filepath), line=0, col=0, end_line=0, end_col=0,
                severity="error", message=f"File not found: {filepath}",
            )],
        )

    # If in a Lake project, use `lake env lean` for proper dependency resolution
    if lake_dir and (lake_dir / "lakefile.lean").exists():
        cmd = [
            str(Path.home() / ".local/bin/lake"),
            "env",
            str(LEAN_BIN),
            str(filepath),
        ]
        cwd = lake_dir
    else:
        cmd = [str(LEAN_BIN), str(filepath)]
        cwd = filepath.parent

    start = time.time()
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30,
        )
        duration_ms = (time.time() - start) * 1000
    except subprocess.TimeoutExpired:
        return LeanResult(
            success=False,
            exit_code=-1,
            messages=[LeanMessage(
                file=str(filepath), line=0, col=0, end_line=0, end_col=0,
                severity="error", message="Lean timed out after 30 seconds.",
            )],
            duration_ms=30000.0,
        )
    except FileNotFoundError:
        return LeanResult(
            success=False,
            exit_code=-1,
            messages=[LeanMessage(
                file=str(filepath), line=0, col=0, end_line=0, end_col=0,
                severity="error", message=f"Lean binary not found at {LEAN_BIN}",
            )],
        )

    messages = parse_lean_output(result.stdout, result.stderr)

    # Lean compiles `sorry` successfully — it's a valid axiom.
    # A proof is only truly complete when:
    # 1. Exit code is 0
    # 2. No error messages
    # 3. No `sorry` or `admit` remaining in the file
    has_sorry_syntax = False
    try:
        code = filepath.read_text()
        # Check for `sorry` or `admit` at the term level (not in comments)
        import re
        # Strip comments first, then check
        stripped = re.sub(r'--.*$', '', code, flags=re.MULTILINE)
        stripped = re.sub(r'/-.*?-/', '', stripped, flags=re.DOTALL)
        has_sorry_syntax = bool(re.search(r'\b(sorry|admit)\b', stripped))
    except Exception:
        pass

    no_errors = not any(m.is_error() for m in messages)
    compiled_ok = result.returncode == 0 and no_errors
    truly_verified = compiled_ok and not has_sorry_syntax

    return LeanResult(
        success=truly_verified,
        exit_code=result.returncode,
        messages=messages,
        raw_stdout=result.stdout,
        raw_stderr=result.stderr,
        duration_ms=duration_ms,
    )


def extract_theorem_report(filepath: Path) -> dict:
    """
    Extract theorem names and whether they're proven (no 'sorry's remaining).
    """
    content = filepath.read_text()

    # Find all theorem statements
    theorem_pattern = re.compile(r"theorem\s+(\w+)\s*(\([^)]*\))?\s*:")
    theorems = [m.group(1) for m in theorem_pattern.finditer(content)]

    # Check for remaining sorries
    has_sorry = "sorry" in content
    has_admit = "admit" in content or "admit" in content

    return {
        "file": str(filepath),
        "theorems": theorems,
        "complete": not has_sorry and not has_admit,
        "has_sorry": has_sorry,
        "line_count": len(content.splitlines()),
    }
