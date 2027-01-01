# `lean` 关卡（Lean 4）

[README](../README.zh-Hans.md) · [English](gate-lean.md) · **简体中文** · [繁體中文](gate-lean.zh-Hant.md)

`lean` 关卡检查以 Lean 4 写成、关于您的函数的数学模型的证明。模型与定理由您批准；证明由 AI 编写，并由 Lean 的 kernel 检查。结果说的是模型：可选的测试向量会把 C 代码与模型比较，但没有任何东西证明两者相等。

目录：

- [安装与检查内容](#安装与检查内容)
  - [Lean 4](#lean-4)
- [在规格中](#在规格中)

## 安装与检查内容

### Lean 4

**安装**：release toolchain 解压到 `/opt/lean/<版本>`，或使用 elan

**规格**：受保护的模型与定理陈述；证明由 AI 编写；kernel + `leanchecker`；通过之前由第二个 kernel（toolchain 附带的 `con-ron`，经 `leanexport` 导出）重新检查每个证明及其依赖的一切：它拒绝时不能通过（`TOOL_ERROR`），无法重新检查时仍通过，并写进 assumptions；只接受标准公理；通过时会列出前提互相矛盾的定理（以 Lean 的 `grind` 能找到的为限；这种证明没有意义，但判决不变）；差分测试向量

**对状态的影响**：模型层级：未证明 → `UNKNOWN`，向量不符 → `RUNTIME_TEST_FAILED`；永远不会产生 `PROVED`

## 在规格中

在 `gates` 中加入 `lean`，再写一个 `lean` 区段，指出受保护的规格文件、可编辑的证明文件、各定理，以及（需要时）测试向量：

```yaml
gates: [compile, static_analysis, sanitizer, cbmc, lean]
lean:
  spec_file: lean/Spec.lean            # 受保护：模型与定理陈述
  proofs: [lean/Proofs.lean]           # 可编辑：证明
  theorems:
    - {name: in_bounds, statement: Spec.clamp_in_bounds, proof: Proofs.clamp_in_bounds_proof}
  vectors:                             # 可选：把 C 代码与模型比较
    generator: lean/Vectors.lean
    driver: tests/vectors_driver.c
```

完整的项目见 [`examples/lean_clamp`](../examples/lean_clamp/README.md)。全部字段见[规格格式](spec-format.md)，该关卡信任什么见[信任模型](trust-model.md)（两者均为繁体中文）。该关卡无法得知的事见[限制](limitations.zh-Hans.md)。
