import Lake
open Lake DSL

package «ProofForge» where
  leanOptions := #[
    ⟨`autoImplicit, false⟩
  ]

@[default_target]
lean_lib ProofForge
