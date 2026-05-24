"""
Tests for ProofForge agent components.
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent.lean_runner import run_lean, parse_lean_output, LeanResult
from agent.prompts import extract_code, format_repair_prompt, SYSTEM_PROMPT
from agent.models import LLMConfig
from agent.db import init_db, save_attempt, get_stats, Attempt
