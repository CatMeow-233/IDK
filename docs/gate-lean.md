# The `lean` gate (Lean 4)

[README](../README.md) · **English** · [简体中文](gate-lean.zh-Hans.md) · [繁體中文](gate-lean.zh-Hant.md)

The `lean` gate checks proofs about a mathematical model of your function, written in Lean 4. You approve the model and the theorems; the AI writes the proofs, and Lean's kernel checks them. The result is about the model: optional test vectors compare the C code with it, but nothing proves that the two are equal.

Contents:

- [Installing it, and what is checked](#installing-it-and-what-is-checked)
  - [Lean 4](#lean-4)
- [In the spec](#in-the-spec)

## Installing it, and what is checked

### Lean 4

**Install**: release toolchain unpacked to `/opt/lean/<version>` or via elan

**Spec**: protected model and theorem statements; the AI writes proofs; kernel + `leanchecker`; before a pass a second kernel (`con-ron`, shipped with the toolchain, fed by its `leanexport`) re-checks each proof and everything under it: a rejection blocks the pass (`TOOL_ERROR`), a proof it could not re-check passes and the assumptions say so; standard axioms only; a pass names the theorems whose hypotheses contradict each other, as far as Lean's `grind` finds it (their proofs say nothing; the verdict stays); differential test vectors

**Status effect**: model level: unproved → `UNKNOWN`, vector mismatch → `RUNTIME_TEST_FAILED`; never `PROVED`

## In the spec

Add `lean` to `gates` and a `lean` section that names the protected spec file, the editable proof files, the theorems and, if you want them, the test vectors:

```yaml
gates: [compile, static_analysis, sanitizer, cbmc, lean]
lean:
  spec_file: lean/Spec.lean            # protected: the model and the theorem statements
  proofs: [lean/Proofs.lean]           # editable: the proofs
  theorems:
    - {name: in_bounds, statement: Spec.clamp_in_bounds, proof: Proofs.clamp_in_bounds_proof}
  vectors:                             # optional: compares the C code with the model
    generator: lean/Vectors.lean
    driver: tests/vectors_driver.c
```

A complete project is [`examples/lean_clamp`](../examples/lean_clamp/README.md). All fields are in the [spec format](spec-format.md), and what the gate trusts is in the [trust model](trust-model.md) (both in Traditional Chinese). What the gate cannot tell is under [Limitations](limitations.md).
