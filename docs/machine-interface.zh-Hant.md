# 給 AI agent 與 CI 的機器介面

[README](../README.zh-Hant.md) · [English](machine-interface.md) · [简体中文](machine-interface.zh-Hans.md) · **繁體中文**

本頁寫給呼叫 Lean C 的程式：CI 工作與 AI agent。它說明每個指令輸出的 JSON、一次執行留下的檔案，以及 agent 修復程式碼的兩種方式。結束代碼見[指令、狀態與設定](commands.zh-Hant.md#狀態與結束代碼)。

目錄：

- [JSON 輸出](#json-輸出)
- [一次執行的檔案](#一次執行的檔案)
- [失敗中的提示](#失敗中的提示)
- [讓 agent 修復程式碼](#讓-agent-修復程式碼)
- [修復政策拒絕什麼](#修復政策拒絕什麼)

## JSON 輸出

使用 `--json`，並依 exit code 或 `status` 分支。以 exit 2、70 或 130 結束時，以及在 `spec approve` 的互動確認中拒絕確認（exit 40）時，不會輸出 JSON 物件，訊息寫到 stderr。成功的 `generate` 回報的 `status` 為 `UNKNOWN`，`exit_code` 為 0。`leanc verify SPEC --json` 的輸出如下：

```json
{
  "command": "verify", "status": "COUNTEREXAMPLE_FOUND", "exit_code": 13,
  "run_id": "verify-20261121T034210Z-7c8afd", "run_dir": ".../.leanc/runs/verify-...",
  "provider": null, "report": ".../report.md", "messages": ["..."],
  "verification": {
    "status": "...", "success": false, "spec_id": "...", "spec_version": 1, "spec_hash": "...",
    "source_hashes": {"src/array_lookup.c": "<sha256>", "...": "..."},
    "approval": {"...": "..."},
    "stages": [{"stage": "cbmc", "outcome": "FAIL", "status": "...", "required": true, "invoked": ["cbmc"],
                "duration_s": 1.2, "summary": "...", "tools": ["cbmc"], "failures": 3}],
    "detected_by": ["asan", "cbmc"], "reasons": ["..."], "assumptions": ["..."], "limitations": ["..."],
    "reason_codes": [{"code": "gate_failed", "stage": "cbmc", "location": null, "detail": "..."}],
    "failures": [{
      "id": "sanitizer:index_equals_count:asan:heap-buffer-overflow", "tool": "asan", "stage": "sanitizer",
      "kind": "...", "property_id": "...", "location": {"file": "src/array_lookup.c", "line": 9, "column": 16, "function": "array_lookup"},
      "inputs": [{"name": "argv", "value": "index_equals_count", "type": null}],
      "description": "...", "raw_ref": "raw/...", "ownership_trace": null
    }]
  }
}
```

`reason_codes`（也在 `verification.json` 中，並列在 `verification.md` 與 `report.md` 的「Reason codes」下）在成功狀態下為空。否則它以未通過的必要階段解釋狀態（`SPEC_UNAPPROVED` 時以規格檢查解釋）；每一項有 `code`、`stage`、`location`（或 `null`）與 `detail`。有具體代碼的 `INCONCLUSIVE` 階段只列出具體代碼；其他結果先給出通用代碼（`gate_failed`、`gate_skipped`、`gate_timeout`、`tool_error`、`gate_inconclusive`）。具體代碼有 `unwind_insufficient`、`vacuous_harness`、`vacuity_unchecked`、`unmodelled_callee`、`undeclared_function`、`project_text_differs`、`harness_condition_assigns`、`property_unproved` 與 `frama_c_model_only_proof`，`inductive` 關卡另有 `inductive_step_failed`、`suspected_non_termination`、`contract_rejected` 與 `loop_without_contract`；`no_formal_gate` 標記既沒有 `cbmc` 關卡也沒有必要 `wp` 關卡的 `UNKNOWN` 規格。請依 `status` 與 `exit_code` 分支；代碼說明原因。

`source_hashes` 給出各關卡所讀的每個所列檔案的 SHA-256，鍵是相對於專案根目錄的路徑（修復之後是修復後的檔案）；規格由 `spec_hash` 表示。`verify`、`repair` 或 `run` 回報成功之前，會把規格與每個所列檔案與工作區比較（原本不存在的檔案必須仍不存在）。只要有一個不同，該次執行就以 `status` `UNKNOWN`（exit 20）結束：`changed_during_run` 列出這些檔案，`verification.success` 為 `false`，而 `verification.status`、`verification.exit_code`、`verification.reasons` 與 `verification.reason_codes` 保留快照的判定。

使修復無法開始、無法寫回，或因批准失效而提前結束的修改，也列在 `changed_during_run`；沒有內容時不輸出該欄位。失敗的結果不做比較；`--no-write` 未寫回的修復後候選也不做比較，它的成功只說明該候選。比較之後的改動偵測不到，因此發佈原始碼的步驟應自行檢查，例如把輸出存為 `out.json`，在專案根目錄執行：

```sh
jq -r '.verification.source_hashes | to_entries[] | "\(.value)  \(.key)"' out.json | sha256sum --check --strict
```

`leanc spec review SPEC --json` 輸出 `spec_id`、`version`、`spec_hash`、`changes_since_approval`（首次批准前為 `null`）、`protected_files` 與 `editable_definitions`：`{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`。`used_by` 列出使用該名稱、而連結進其中的已批准檔案都沒有定義它的程式；`replaceable_in` 列出只以非強定義形式定義該名稱的原生驅動程式，以及在 harness 檔以外的檔案中定義該名稱的 harness；`programs[].names` 和 `programs[].replaceable` 是每個程式的這幾類名稱。

每個指定的程式都已讀取時 `complete` 為 true。inductive harness 永遠是 `"read": false`、`"tool": "not read by any tool"` 的程式，所以有 `inductive` 區段的 spec 的 `"complete"` 永遠是 false。列表完整或不適用（C++、既無 harness 也無原生驅動程式）時 exit 0，有已批准程式為 `NOT READ` 時 exit 30。它不向專案寫入任何內容。

`leanc spec strength SPEC --json` 輸出它也存為 `strength.json` 的記錄：`spec_id`、`version`、`spec_hash`、`approved`、`source_hashes`、`gates`（判定關卡）、`gates_not_asked`（規格中沒有參與判定的關卡）、`functions_not_judged`（每個沒有任何改動版本得到判定的已編譯函式的 `"file:line:name"`）、`generated`、`not_built`、`unchanged_object`、`not_started`、`stopped_by`（`max-mutants`、`time-budget` 或 `null`）與 `mutants`：`[{"file", "line", "column", "function", "operator", "before", "after", "verdict", "outcomes"}]`。`verdict` 為 `survived`、`formal-gate-passed`、`no-verdict`、`caught` 或 `refused`（被編譯或完整性關卡擋下，所以沒有判定）；`outcomes` 是每個執行過的關卡及其結果。

## 一次執行的檔案

執行目錄結構：

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         （修復回合：repair/round-N/verify/）
    verification.json  verification.md
    snapshot/   實際被驗證的原始碼
    approved/   只含受保護檔；在此再讀一次 harness 與驅動程式，結果必須相同
    raw/        工具原始輸出：cbmc-verify.json、compile/、integrity/、static_analysis/（SARIF）、sanitizer/、wp/、lean/
    logs/       工具呼叫的 stdout / stderr，依執行順序編號；不含 CBMC 的結果（在 raw/）、clang 的語法樹與 cbmc 關卡的符號表
    build/
```

主控台文字、`report.md`、`verification.md` 與 `leanc.log` 會把控制字元（換行與定位字元除外）顯示為 `\xNN`，因此取自受測程式碼的文字不能改寫終端機畫面。`raw/`、`logs/` 下的檔案與 JSON 輸出中的值不做這種轉換。

## 失敗中的提示

記憶體洩漏的失敗還帶有 [`ownership_trace`](gate-sanitizer.zh-Hant.md#洩漏的區塊在哪裡遺失ownership_trace)。

測試案例以錯誤的 exit code 結束時，該失敗的 `explanation` 會引用測試程式 stderr 的最後幾行。受測程式碼也能寫入這些內容，因此它們只是提示，不是證據。

可編輯程式碼中某個迴圈的 unwinding assertion 失敗，而且 CBMC trace 的最後幾次迭代只執行可編輯程式碼（沒有經過可能讀取新輸入的 harness 樁函式、標頭檔輔助函式或函式庫函式）、寫入的值也與前一次迭代完全相同時，該失敗的 `explanation`、階段摘要和 `repair` 的訊息會說明這些迭代沒有改變任何東西：提高界限之前先檢查迴圈是否有進展。這是提示，不是不終止的證明；狀態仍為 `UNKNOWN`，也不會自動修復該迴圈。

## 讓 agent 修復程式碼

agent 修正程式碼有兩種方式：

1. **外部 agent 迴圈。** 執行 `leanc verify SPEC --json`，讀取 `verification.failures`（位置、輸入、性質）與 `raw_ref`。只修改 `sources.editable` 列出的檔案（規格有時還包括 `inductive.contracts` 或 `lean.proofs`），然後再驗證。遇到 exit 0，或 40（需要人處理）、20/21/30（不是程式碼缺陷，請看 `reasons` 與 `reason_codes`；`loop_without_contract`、`contract_rejected` 與 `inductive_step_failed` 需要修改 `inductive.contracts`；只有 inductive harness 中的迴圈需要人來處理，把該 harness 函式寫成沒有迴圈）時停止。帶有 `changed_during_run` 的 exit 20 不必停止：`verify` 執行期間規格或所列檔案被修改，請再驗證一次。
2. **內建迴圈。** 執行 `leanc run SPEC --provider openai --json`（或 `repair`）。Lean C 會呼叫模型、對每個補丁做政策檢查，並且只把所有必要關卡都通過的候選寫回：驗證通過的候選（`VERIFIED_BOUNDED` / `VERIFIED_INDUCTIVE` / `PROVED`），或者在既沒有 `cbmc` 也沒有 `wp` 關卡的規格中狀態仍為 `UNKNOWN` 的候選（`--no-write` 不把修復後的候選寫回；在 `run` 中，生成缺少的來源檔或以 `--regenerate` 重新生成時仍會寫入 `sources.editable`）。執行期間您對可編輯檔的修改會保留：不會以生成的程式碼覆蓋，修復不會開始，或者已完成的候選留在該次執行的 `verified-candidate/`（只有在最後一次檢查與寫入之間那一刻的修改偵測不到）。

## 修復政策拒絕什麼

修復政策會拒絕以下補丁：寫入可編輯檔以外的檔案、加入 `__CPROVER_*` / `LEANC_*` / `__builtin_assume`、刪除 `assert`、抑制警告或 sanitizer、`#include` 逃逸、`system`/`exec`/`fork`/`socket`、inline asm、把目標函式掏空，以及過大的補丁。重複的補丁會被判定為循環。結果變成 `UNKNOWN`/`TIMEOUT` 不算改善；失敗只有在它的關卡對新候選得出完整判決時才算已修正（沒有執行、無法建置測試程式、出錯、逾時或留下未檢查部分的關卡沒有修正任何東西）。一旦剩下關卡的任何結果都無法讓候選成為改善，這些關卡在該回合中為 `SKIPPED`。

下一個 prompt 會顯示最近一個被拒絕或還原的候選：它的差異、違反的政策、新的或位置不同的錯誤與失敗，以及每個執行了卻沒有得出完整判決的關卡的摘要。使用 `inductive` 關卡時，契約檔必須通過子句文法（`LOOP_CONTRACT`）；在只剩證明關卡未通過、且其中包含 `inductive` 的回合，修改其他任何檔案都會在驗證前被拒絕（`CONTRACTS_ONLY_ROUND`）；而當 `inductive` 關卡在修復階段開始時沒有通過時，C 程式碼與開始時不同、且通過 `inductive` 關卡的候選會在驗證後被拒絕（`INDUCTIVE_CODE_EDIT`）：它永遠不會被接受或寫回，其原始檔留在 `repair/round-<n>/blocked-candidate/` 供人審查。修復衡量進展時，`inductive` 階段的原因代碼與失敗一起計算。
