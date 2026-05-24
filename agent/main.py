#!/usr/bin/env python3
"""
ProofForge — AI-Augmented Formal Proof Verification

main.py: Core orchestration loop.
  1. Load problem file (Lean 4 with `sorry`)
  2. LLM generates initial proof
  3. Lean verifier checks the proof
  4. If fail → error feedback → LLM repairs → retry
  5. Repeat until success or budget exhausted

Usage:
  python -m agent.main solve Problems/ReverseReverse.lean
  python -m agent.main solve Problems/ReverseReverse.lean --max-attempts 10
  python -m agent.main solve Problems/ReverseReverse.lean --model openrouter/auto
  python -m agent.main batch Problems/ --limit 5
  python -m agent.main stats
"""

import sys
import time
import argparse
import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

from .lean_runner import run_lean, extract_theorem_report, LeanResult
from .prompts import (
    SYSTEM_PROMPT,
    format_problem_prompt,
    format_repair_prompt,
    extract_code,
)
from .models import LLMConfig, LLMResponse, generate_proof, chat_completion
from .db import init_db, save_attempt, get_attempts, get_stats, Attempt

PROJECT_ROOT = Path(__file__).parent.parent
PROBLEMS_DIR = PROJECT_ROOT / "Problems"


@dataclass
class SolveResult:
    """Result of solving a single problem."""
    problem_name: str
    problem_file: str
    status: str  # "verified" | "failed" | "error"
    final_code: str = ""
    attempts: list[dict] = field(default_factory=list)
    total_attempts: int = 0
    total_duration_ms: float = 0.0
    model: str = ""


def load_problem(filepath: Path) -> dict:
    """Load a problem file and extract metadata."""
    content = filepath.read_text()

    # Extract description from comments
    description = ""
    for line in content.split("\n"):
        if line.strip().startswith("-- Problem:") or line.strip().startswith("--"):
            desc_line = line.strip().lstrip("- ").strip()
            if desc_line:
                description = desc_line
                break

    # Find the first theorem name
    import re
    theorem_match = re.search(r"theorem\s+(\w+)", content)
    name = theorem_match.group(1) if theorem_match else filepath.stem

    return {
        "name": name,
        "file": str(filepath),
        "description": description,
        "starter": content,
        "category": filepath.parent.name,
        "difficulty": "unknown",
    }


def solve_problem(
    filepath: Path,
    config: Optional[LLMConfig] = None,
    max_attempts: int = 5,
    verbose: bool = True,
) -> SolveResult:
    """
    Core solve loop:
    1. Load problem
    2. LLM generates proof → Lean verifies → repair loop
    """
    if config is None:
        config = LLMConfig()

    problem = load_problem(filepath)
    result = SolveResult(
        problem_name=problem["name"],
        problem_file=str(filepath),
        model=config.model,
        status="pending",
    )

    # Create a temp Lean file for the agent output
    import tempfile
    import shutil

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".lean", delete=False, dir=PROJECT_ROOT
    ) as tmp:
        temp_path = tmp.name

    current_code = problem["starter"]

    try:
        for attempt_num in range(1, max_attempts + 1):
            if verbose:
                print(f"\n{'='*60}")
                print(f"Attempt {attempt_num}/{max_attempts} — {problem['name']}")
                print(f"{'='*60}")

            # Step 1: Generate or repair
            if attempt_num == 1:
                # First attempt: generate from problem description
                user_prompt = format_problem_prompt(problem)
                response = generate_proof(SYSTEM_PROMPT, user_prompt, config)
            else:
                # Repair attempt: run Lean, get errors, feed back
                Path(temp_path).write_text(current_code)
                lean_result = run_lean(
                    Path(temp_path),
                    lake_dir=PROJECT_ROOT,
                )

                # lean_result.success already checks for errors AND `sorry`
                if lean_result.success:
                    if verbose:
                        print("✓ Lean verified — no errors, no sorries.")
                    result.status = "verified"
                    result.final_code = current_code
                    result.attempts[-1]["status"] = "success"
                    break

                error_text = lean_result.error_summary()
                if verbose:
                    print(f"Errors from Lean:\n{error_text[:500]}")

                repair_prompt = format_repair_prompt(
                    errors=error_text, code=current_code
                )

                messages = [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": repair_prompt},
                ]
                response = chat_completion(messages, config)

            if not response.success:
                print(f"LLM error: {response.error}")
                result.attempts.append({
                    "attempt": attempt_num,
                    "status": "error",
                    "error": response.error,
                })
                break

            # Step 2: Extract code from response
            new_code = extract_code(response.content)
            if verbose:
                print(f"LLM response ({len(new_code)} chars):")
                print(new_code[:300] + ("..." if len(new_code) > 300 else ""))

            current_code = new_code

            # Step 3: Write to temp file and run Lean
            Path(temp_path).write_text(current_code)
            lean_result = run_lean(
                Path(temp_path),
                lake_dir=PROJECT_ROOT,
            )

            # Step 4: Record attempt
            lean_messages_json = json.dumps(
                [{
                    "file": m.file,
                    "line": m.line,
                    "col": m.col,
                    "severity": m.severity,
                    "message": m.message,
                } for m in lean_result.messages]
            )

            attempt_record = {
                "attempt": attempt_num,
                "status": "success" if lean_result.success else "failed",
                "code": current_code,
                "errors": lean_result.error_summary(),
                "duration_ms": lean_result.duration_ms + response.duration_ms,
                "lean_duration_ms": lean_result.duration_ms,
                "llm_duration_ms": response.duration_ms,
                "token_usage": response.token_usage,
            }
            result.attempts.append(attempt_record)

            # Save to DB
            db_attempt = Attempt(
                problem_name=problem["name"],
                problem_file=str(filepath),
                model=config.model,
                attempt_number=attempt_num,
                status="success" if lean_result.success else "failed",
                code=current_code,
                error_message=lean_result.error_summary(),
                lean_messages_json=lean_messages_json,
                duration_ms=lean_result.duration_ms + response.duration_ms,
                token_usage_json=json.dumps(response.token_usage),
            )
            save_attempt(db_attempt)

            # Check for success (lean_result already checks for errors + sorries)
            if lean_result.success:
                result.status = "verified"
                result.final_code = current_code
                result.total_attempts = attempt_num
                result.total_duration_ms = sum(
                    a.get("duration_ms", 0) for a in result.attempts
                )
                if verbose:
                    print(f"✅ VERIFIED in {attempt_num} attempt(s)")
                break

            if verbose:
                if attempt_num >= max_attempts:
                    print(f"❌ FAILED after {max_attempts} attempts")
                    print(f"Last error:\n{lean_result.error_summary()}")

        else:
            result.status = "failed"
            result.total_attempts = max_attempts

    finally:
        # Cleanup
        try:
            Path(temp_path).unlink(missing_ok=True)
        except Exception:
            pass

    return result


def solve_cli(args):
    """CLI command: solve a single problem."""
    filepath = Path(args.file).resolve()
    if not filepath.exists():
        print(f"Error: File not found: {filepath}")
        sys.exit(1)

    config = LLMConfig(
        provider=args.provider,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )

    print(f"ProofForge 💠")
    print(f"Provider: {config.provider}")
    print(f"Model: {config.model}")
    print(f"Problem: {filepath.name}")
    print(f"Max attempts: {args.max_attempts}")

    start = time.time()
    result = solve_problem(
        filepath,
        config=config,
        max_attempts=args.max_attempts,
        verbose=not args.quiet,
    )
    elapsed = time.time() - start

    # Print final report
    print(f"\n{'='*60}")
    print(f"RESULT: {result.problem_name} — {result.status.upper()}")
    print(f"{'='*60}")
    print(f"  Model:        {result.model}")
    print(f"  Attempts:     {result.total_attempts}")
    print(f"  Status:       {result.status}")
    print(f"  Duration:     {elapsed:.1f}s")
    print(f"  LLM duration: {sum(a.get('llm_duration_ms', 0) for a in result.attempts)/1000:.1f}s")
    print(f"  Lean duration: {sum(a.get('lean_duration_ms', 0) for a in result.attempts)/1000:.1f}s")

    if result.status == "verified" and result.final_code:
        print(f"\nFinal proof:\n{result.final_code[:500]}")
        if len(result.final_code) > 500:
            print("... (truncated)")

    return result


def batch_cli(args):
    """CLI command: run multiple problems."""
    dir_path = Path(args.dir).resolve()
    if not dir_path.is_dir():
        print(f"Error: Not a directory: {dir_path}")
        sys.exit(1)

    config = LLMConfig(
        provider=args.provider,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )

    # Find all .lean files with `sorry`
    import re
    files = sorted(dir_path.glob("*.lean"))
    problems_to_solve = []
    for f in files:
        content = f.read_text()
        if "sorry" in content:
            name = re.search(r"theorem\s+(\w+)", content)
            problems_to_solve.append((f, name.group(1) if name else f.stem))

    if not problems_to_solve:
        print("No unsolved problems found (no 'sorry' in any file).")
        return

    print(f"ProofForge — Batch Mode")
    print(f"Model: {config.model}")
    print(f"Problems: {len(problems_to_solve)}")
    if args.limit:
        problems_to_solve = problems_to_solve[:args.limit]
        print(f"Limited to: {args.limit}")

    results = []
    for i, (filepath, name) in enumerate(problems_to_solve):
        print(f"\n{'#'*60}")
        print(f"Problem {i+1}/{len(problems_to_solve)}: {name}")
        print(f"{'#'*60}")

        result = solve_problem(
            filepath,
            config=config,
            max_attempts=args.max_attempts,
            verbose=not args.quiet,
        )
        results.append(result)

    # Summary
    verified = sum(1 for r in results if r.status == "verified")
    print(f"\n{'='*60}")
    print(f"BATCH SUMMARY")
    print(f"{'='*60}")
    print(f"  Total:    {len(results)}")
    print(f"  Verified: {verified}")
    print(f"  Failed:   {len(results) - verified}")
    print(f"  Rate:     {verified/len(results)*100:.1f}%")
    if verified < len(results):
        failed = [r.problem_name for r in results if r.status != "verified"]
        print(f"  Failures: {', '.join(failed)}")


def stats_cli(_args):
    """CLI command: show statistics."""
    init_db()
    stats = get_stats()
    print(f"ProofForge — Statistics")
    print(f"{'='*40}")
    print(f"  Total attempts: {stats['total_attempts']}")
    print(f"  Successes:      {stats['successes']}")
    print(f"  Failures:       {stats['failure_count']}")
    print(f"  Success rate:   {stats['success_rate']:.1f}%")


def main():
    parser = argparse.ArgumentParser(
        description="ProofForge — AI-Augmented Formal Proof Verification",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command")

    # solve
    solve_parser = subparsers.add_parser("solve", help="Solve a single problem")
    solve_parser.add_argument("file", help="Path to .lean problem file")
    solve_parser.add_argument("--provider", default="openai", help="LLM provider (openai/openrouter/vllm/deepseek/ollama)")
    solve_parser.add_argument("--model", default="gpt-4.1-mini", help="LLM model")
    solve_parser.add_argument("--max-attempts", type=int, default=5, help="Max repair attempts")
    solve_parser.add_argument("--max-tokens", type=int, default=2048, help="Max tokens per request")
    solve_parser.add_argument("--temperature", type=float, default=0.1, help="LLM temperature")
    solve_parser.add_argument("--quiet", action="store_true", help="Suppress verbose output")
    solve_parser.set_defaults(func=solve_cli)

    # batch
    batch_parser = subparsers.add_parser("batch", help="Run multiple problems")
    batch_parser.add_argument("dir", help="Directory containing .lean problems")
    batch_parser.add_argument("--limit", type=int, help="Max problems to solve")
    batch_parser.add_argument("--provider", default="openai", help="LLM provider")
    batch_parser.add_argument("--model", default="gpt-4.1-mini", help="LLM model")
    batch_parser.add_argument("--max-attempts", type=int, default=5, help="Max repair attempts")
    batch_parser.add_argument("--max-tokens", type=int, default=2048, help="Max tokens per request")
    batch_parser.add_argument("--temperature", type=float, default=0.1, help="LLM temperature")
    batch_parser.add_argument("--quiet", action="store_true", help="Suppress verbose output")
    batch_parser.set_defaults(func=batch_cli)

    # stats
    stats_parser = subparsers.add_parser("stats", help="Show statistics")
    stats_parser.set_defaults(func=stats_cli)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        sys.exit(1)

    init_db()
    args.func(args)


if __name__ == "__main__":
    main()
