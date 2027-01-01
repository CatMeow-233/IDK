# `lean` 關卡（Lean 4）

[README](../README.zh-Hant.md) · [English](gate-lean.md) · [简体中文](gate-lean.zh-Hans.md) · **繁體中文**

`lean` 關卡檢查以 Lean 4 寫成、關於您的函式的數學模型的證明。模型與定理由您批准；證明由 AI 撰寫，並由 Lean 的 kernel 檢查。結果說的是模型：可選的測試向量會把 C 程式碼與模型比較，但沒有任何東西證明兩者相等。

目錄：

- [安裝與檢查內容](#安裝與檢查內容)
  - [Lean 4](#lean-4)
- [在規格中](#在規格中)

## 安裝與檢查內容

### Lean 4

**安裝**：release toolchain 解壓到 `/opt/lean/<版本>`，或使用 elan

**規格**：受保護的模型與定理敘述；證明由 AI 撰寫；kernel + `leanchecker`；通過之前由第二個 kernel（toolchain 附帶的 `con-ron`，經 `leanexport` 匯出）重新檢查每個證明及其依賴的一切：它拒絕時不能通過（`TOOL_ERROR`），無法重新檢查時仍通過，並寫進 assumptions；只接受標準公理；通過時會列出前提互相矛盾的定理（以 Lean 的 `grind` 能找到的為限；這種證明沒有意義，但判決不變）；差分測試向量

**對狀態的影響**：模型層級：未證明 → `UNKNOWN`，向量不符 → `RUNTIME_TEST_FAILED`；永遠不會產生 `PROVED`

## 在規格中

在 `gates` 中加入 `lean`，再寫一個 `lean` 區段，指出受保護的規格檔、可編輯的證明檔、各定理，以及（需要時）測試向量：

```yaml
gates: [compile, static_analysis, sanitizer, cbmc, lean]
lean:
  spec_file: lean/Spec.lean            # 受保護：模型與定理敘述
  proofs: [lean/Proofs.lean]           # 可編輯：證明
  theorems:
    - {name: in_bounds, statement: Spec.clamp_in_bounds, proof: Proofs.clamp_in_bounds_proof}
  vectors:                             # 可選：把 C 程式碼與模型比較
    generator: lean/Vectors.lean
    driver: tests/vectors_driver.c
```

完整的專案見 [`examples/lean_clamp`](../examples/lean_clamp/README.md)。全部欄位見[規格格式](spec-format.md)，該關卡信任什麼見[信任模型](trust-model.md)。該關卡無法得知的事見[限制](limitations.zh-Hant.md)。
