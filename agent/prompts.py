"""
prompts.py — Prompt templates for ProofForge LLM interactions.
"""

SYSTEM_PROMPT = """You are an expert in the Lean 4 theorem prover and proof assistant.

Your task is to write Lean 4 proofs that compile correctly. Follow these rules:
1. Return ONLY valid Lean 4 code, no explanations, no markdown fences.
2. Replace `sorry` with a complete proof tactic block.
3. Use `simp`, `omega`, `induction`, `cases`, `rw`, `apply`, `exact`, `intro`, `refine` as appropriate.
4. Use `by` blocks with tactics for non-trivial proofs.
5. Do NOT modify the theorem statement — only fill in the proof.
6. Do NOT use non-existent tactics or syntax.
7. If you need library imports, include them but prefer the standard Lean 4 prelude.

Common patterns:
- `simp` for simple rewrites and arithmetic
- `omega` for linear arithmetic on Nat/Int
- `induction` for recursive data structures (lists, natural numbers)
- `cases` for case analysis
- `intro` to introduce hypotheses
- `apply` to use an existing theorem
- `rw` to rewrite using an equality
- `exact` to provide a direct proof term
"""

REPAIR_PROMPT_TEMPLATE = """Your previous proof attempt failed to compile. Here are the Lean compiler errors:

{errors}

Here is your original code:
```lean
{code}
```

Fix the proof while preserving the theorem statement exactly.
Return ONLY the corrected Lean 4 code, no explanations, no markdown fences.

Common fixes:
- If you get "unknown identifier", check spelling or use a different tactic
- If you get "type mismatch", check your induction hypothesis usage
- If you get "unsolved goals", add more proof steps
- If you get "simp made no progress", try `rw` or a different approach
- For `List` operations, remember: `simp` knows about `reverse`, `length`, `++`, `map`
- For `Nat` arithmetic, `omega` handles linear arithmetic; for non-linear, use `ring` or manual induction
"""

PROBLEM_PROMPT_TEMPLATE = """Prove the following theorem in Lean 4:

{problem_description}

Starter code:
```lean
{starter_code}
```

Replace `sorry` with a complete proof. Return ONLY valid Lean 4 code, no explanations."""


def format_problem_prompt(problem: dict) -> str:
    """Build the initial problem prompt."""
    return PROBLEM_PROMPT_TEMPLATE.format(
        problem_description=problem.get("description", problem.get("name", "")),
        starter_code=problem.get("starter", ""),
    )


def format_repair_prompt(errors: str, code: str) -> str:
    """Build the repair prompt with errors."""
    return REPAIR_PROMPT_TEMPLATE.format(errors=errors, code=code)


def extract_code(response: str) -> str:
    """
    Extract Lean code from an LLM response.
    Handles code fences, markdown, and raw code.
    """
    import re

    # Try extracting from ```lean ... ``` or ``` ... ``` blocks
    code_fence = re.search(r"```(?:lean4?)?\s*\n(.*?)```", response, re.DOTALL)
    if code_fence:
        return code_fence.group(1).strip()

    # If no fences, return the whole response
    return response.strip()
