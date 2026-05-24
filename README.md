# ProofForge 💠

**AI-Augmented Formal Proof Verification**

Modern LLMs are powerful but unreliable. ProofForge explores a safer pattern: let language models generate candidate reasoning, but require every accepted result to pass a formal verifier. The system uses Lean 4 as a correctness oracle and studies how repair loops, prompt design, and retrieval affect proof success.

```
AI proposes → Formal system verifies → Human inspects
```

## Architecture

```
User problem
     ↓
Problem normalizer
     ↓
LLM generates theorem + proof attempt
     ↓
Lean 4 compiler checks proof
     ↓
If fail:
  error parser extracts Lean diagnostics
     ↓
LLM repairs proof
     ↓
Repeat until success or budget exhausted
     ↓
Verified result + report
```

## Quick Start

```bash
# Install Lean 4 (via elan or direct)
curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh

# Clone and set up
cd proof-forge
lake build                    # Build the Lean project
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

```bash
# Solve a single problem
python -m agent.main solve Problems/NatAddZero.lean

# Solve with specific model
python -m agent.main solve Problems/ReverseReverse.lean --model openrouter/auto

# Run a batch of problems
python -m agent.main batch Problems/ --limit 5

# Show statistics
python -m agent.main stats
```

## Example Output

```
ProofForge 💠
Model: openrouter/auto
Problem: ReverseReverse.lean
Max attempts: 5

Attempt 1/5 — reverse_reverse
LLM response (142 chars)

============================================================
RESULT: reverse_reverse — VERIFIED
============================================================
  Model:        openrouter/auto
  Attempts:     4
  Status:       verified
  Duration:     38.2s

Final proof:
theorem reverse_reverse (xs : List α) : xs.reverse.reverse = xs := by
 induction xs with
 | nil => simp
 | cons x xs ih => simp [ih]
```

## Project Structure

```
├── lakefile.lean           # Lake project config
├── lean-toolchain          # Pinned Lean version
├── ProofForge/             # Lean library
├── Problems/               # Theorem problem files
├── agent/                  # Python agent
│   ├── main.py             # CLI + solve loop
│   ├── lean_runner.py      # Lean 4 runner + parser
│   ├── prompts.py          # LLM prompt templates
│   ├── models.py           # LLM client abstraction
│   └── db.py               # SQLite attempt history
├── benchmarks/             # Problem dataset
├── tests/                  # Unit tests
└── requirements.txt
```

## Supported Models

- OpenAI API
- OpenRouter
- Local vLLM
- Ollama
- DeepSeek

Configure via environment variables (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`, etc.) or flags.

## Benchmark

The `benchmarks/problems.jsonl` file contains 10 problems across:
- **Trivial:** Nat add zero, zero add, append nil
- **Easy:** Add comm, add assoc, reverse reverse, length append, map id, reverse length, append assoc

Tracked metrics: success rate, attempt count, tokens/cost, time-to-proof, failure mode, model.

## Roadmap

- [x] Lean 4 project + core agent loop
- [x] Repair loop with error feedback
- [x] SQLite attempt history
- [x] Test suite (7 tests passing)
- [ ] Phase 3: RAG over Mathlib docs
- [ ] Phase 4: 50-100 problem benchmark suite
- [ ] Phase 5: React dashboard
- [ ] Stretch: Code verification mode (C++/Python + formal spec)

## License

MIT — Built for research and education.
