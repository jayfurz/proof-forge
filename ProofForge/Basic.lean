-- Basic theorems and helper definitions for ProofForge

namespace ProofForge

-- Simple identity theorems
theorem add_zero (n : Nat) : n + 0 = n := by
  simp

theorem zero_add (n : Nat) : 0 + n = n := by
  simp

theorem add_comm (a b : Nat) : a + b = b + a := by
  omega

theorem add_assoc (a b c : Nat) : a + b + c = a + (b + c) := by
  omega

end ProofForge
