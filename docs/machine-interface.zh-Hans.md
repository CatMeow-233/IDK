# 面向 AI agent 与 CI 的机器接口

[README](../README.zh-Hans.md) · [English](machine-interface.md) · **简体中文** · [繁體中文](machine-interface.zh-Hant.md)

本页写给调用 Lean C 的程序：CI 任务与 AI agent。它说明每个命令输出的 JSON、一次运行留下的文件，以及 agent 修复代码的两种方式。退出码见[命令、状态与设置](commands.zh-Hans.md#状态与退出码)。

目录：

- [JSON 输出](#json-输出)
- [一次运行的文件](#一次运行的文件)
- [失败中的提示](#失败中的提示)
- [让 agent 修复代码](#让-agent-修复代码)
- [修复策略拒绝什么](#修复策略拒绝什么)

## JSON 输出

使用 `--json`，并按退出码或 `status` 分支。以 exit 2、70 或 130 结束时，以及在 `spec approve` 的交互确认中拒绝确认（exit 40）时，不会输出 JSON 对象，消息写到 stderr。成功的 `generate` 报告的 `status` 为 `UNKNOWN`，`exit_code` 为 0。`leanc verify SPEC --json` 的输出如下：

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

`reason_codes`（也在 `verification.json` 中，并列在 `verification.md` 与 `report.md` 的“Reason codes”下）在成功状态下为空。否则它以未通过的必需阶段解释状态（`SPEC_UNAPPROVED` 时以规格检查解释）；每一项有 `code`、`stage`、`location`（或 `null`）与 `detail`。有具体代码的 `INCONCLUSIVE` 阶段只列出具体代码；其他结果先给出通用代码（`gate_failed`、`gate_skipped`、`gate_timeout`、`tool_error`、`gate_inconclusive`）。具体代码有 `unwind_insufficient`、`vacuous_harness`、`vacuity_unchecked`、`unmodelled_callee`、`undeclared_function`、`project_text_differs`、`harness_condition_assigns`、`property_unproved` 与 `frama_c_model_only_proof`，`inductive` 关卡另有 `inductive_step_failed`、`suspected_non_termination`、`contract_rejected` 与 `loop_without_contract`；`no_formal_gate` 标记既没有 `cbmc` 关卡也没有必需 `wp` 关卡的 `UNKNOWN` 规格。请按 `status` 与 `exit_code` 分支；代码说明原因。

`source_hashes` 给出各关卡所读的每个所列文件的 SHA-256，键是相对于项目根目录的路径（修复之后是修复后的文件）；规格由 `spec_hash` 表示。`verify`、`repair` 或 `run` 报告成功之前，会把规格与每个所列文件与工作区比较（原本不存在的文件必须仍不存在）。只要有一个不同，该次运行就以 `status` `UNKNOWN`（exit 20）结束：`changed_during_run` 列出这些文件，`verification.success` 为 `false`，而 `verification.status`、`verification.exit_code`、`verification.reasons` 与 `verification.reason_codes` 保留快照的判定。

使修复无法开始、无法写回，或因批准失效而提前结束的修改，也列在 `changed_during_run`；没有内容时不输出该字段。失败的结果不做比较；`--no-write` 未写回的修复后候选也不做比较，它的成功只说明该候选。比较之后的改动检测不到，因此发布源代码的步骤应自行检查，例如把输出存为 `out.json`，在项目根目录运行：

```sh
jq -r '.verification.source_hashes | to_entries[] | "\(.value)  \(.key)"' out.json | sha256sum --check --strict
```

`leanc spec review SPEC --json` 输出 `spec_id`、`version`、`spec_hash`、`changes_since_approval`（首次批准前为 `null`）、`protected_files` 与 `editable_definitions`：`{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`。`used_by` 列出使用该名称、而链接进其中的已批准文件都没有定义它的程序；`replaceable_in` 列出只以非强定义形式定义该名称的原生驱动程序，以及在 harness 文件以外的文件中定义该名称的 harness；`programs[].names` 和 `programs[].replaceable` 是每个程序的这几类名称。

每个指定的程序都已读取时 `complete` 为 true。inductive harness 永远是 `"read": false`、`"tool": "not read by any tool"` 的程序，所以有 `inductive` 段的 spec 的 `"complete"` 永远是 false。列表完整或不适用（C++、既无 harness 也无原生驱动程序）时 exit 0，有已批准程序为 `NOT READ` 时 exit 30。它不向项目写入任何内容。

`leanc spec strength SPEC --json` 输出它也存为 `strength.json` 的记录：`spec_id`、`version`、`spec_hash`、`approved`、`source_hashes`、`gates`（判定关卡）、`gates_not_asked`（规格中没有参与判定的关卡）、`functions_not_judged`（每个没有任何改动版本得到判定的已编译函数的 `"file:line:name"`）、`generated`、`not_built`、`unchanged_object`、`not_started`、`stopped_by`（`max-mutants`、`time-budget` 或 `null`）与 `mutants`：`[{"file", "line", "column", "function", "operator", "before", "after", "verdict", "outcomes"}]`。`verdict` 为 `survived`、`formal-gate-passed`、`no-verdict`、`caught` 或 `refused`（被编译或完整性关卡挡下，所以没有判定）；`outcomes` 是每个运行过的关卡及其结果。

## 一次运行的文件

运行目录结构：

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         （修复轮次：repair/round-N/verify/）
    verification.json  verification.md
    snapshot/   实际被验证的源代码
    approved/   只含受保护文件；在此再读一次 harness 与驱动程序，结果必须相同
    raw/        工具原始输出：cbmc-verify.json、compile/、integrity/、static_analysis/（SARIF）、sanitizer/、wp/、lean/
    logs/       工具调用的 stdout / stderr，按执行顺序编号；不含 CBMC 的结果（在 raw/）、clang 的语法树与 cbmc 关卡的符号表
    build/
```

控制台文字、`report.md`、`verification.md` 与 `leanc.log` 会把控制字符（换行与制表符除外）显示为 `\xNN`，因此取自被测代码的文字不能改写终端画面。`raw/`、`logs/` 下的文件与 JSON 输出中的值不做这种转换。

## 失败中的提示

内存泄漏的失败还带有 [`ownership_trace`](gate-sanitizer.zh-Hans.md#泄漏的块在哪里丢失ownership_trace)。

测试用例以错误的退出码结束时，该失败的 `explanation` 会引用测试程序 stderr 的最后几行。被测代码也能写入这些内容，因此它们只是提示，不是证据。

可编辑代码中某个循环的 unwinding assertion 失败，而且 CBMC trace 的最后几次迭代只执行可编辑代码（没有经过可能读取新输入的 harness 桩函数、头文件辅助函数或库函数）、写入的值也与前一次迭代完全相同时，该失败的 `explanation`、阶段摘要和 `repair` 的消息会说明这些迭代没有改变任何东西：提高界限之前先检查循环是否有进展。这是提示，不是不终止的证明；状态仍为 `UNKNOWN`，也不会自动修复该循环。

## 让 agent 修复代码

agent 修正代码有两种方式：

1. **外部 agent 循环。** 运行 `leanc verify SPEC --json`，读取 `verification.failures`（位置、输入、性质）与 `raw_ref`。只修改 `sources.editable` 列出的文件（规格有时还包括 `inductive.contracts` 或 `lean.proofs`），然后再验证。遇到 exit 0，或 40（需要人处理）、20/21/30（不是代码缺陷，请看 `reasons` 与 `reason_codes`；`loop_without_contract`、`contract_rejected` 与 `inductive_step_failed` 需要修改 `inductive.contracts`；只有 inductive harness 中的循环需要人来处理，把该 harness 函数写成没有循环）时停止。带有 `changed_during_run` 的 exit 20 不必停止：`verify` 运行期间规格或所列文件被修改，请再验证一次。
2. **内置循环。** 运行 `leanc run SPEC --provider openai --json`（或 `repair`）。Lean C 会调用模型、对每个补丁做策略检查，并且只把所有必需关卡都通过的候选写回：验证通过的候选（`VERIFIED_BOUNDED` / `VERIFIED_INDUCTIVE` / `PROVED`），或者在既没有 `cbmc` 也没有 `wp` 关卡的规格中状态仍为 `UNKNOWN` 的候选（`--no-write` 不把修复后的候选写回；在 `run` 中，生成缺少的源文件或以 `--regenerate` 重新生成时仍会写入 `sources.editable`）。运行期间您对可编辑文件的修改会保留：不会以生成的代码覆盖，修复不会开始，或者已完成的候选留在该次运行的 `verified-candidate/`（只有在最后一次检查与写入之间那一刻的修改检测不到）。

## 修复策略拒绝什么

修复策略会拒绝以下补丁：写入可编辑文件以外的文件、加入 `__CPROVER_*` / `LEANC_*` / `__builtin_assume`、删除 `assert`、抑制警告或 sanitizer、`#include` 逃逸、`system`/`exec`/`fork`/`socket`、inline asm、把目标函数掏空，以及过大的补丁。重复的补丁会被判定为循环。结果变成 `UNKNOWN`/`TIMEOUT` 不算改善；失败只有在它的关卡对新候选得出完整判决时才算已修复（没有运行、无法构建测试程序、出错、超时或留下未检查部分的关卡没有修复任何东西）。一旦剩余关卡的任何结果都无法让候选成为改善，这些关卡在该轮中为 `SKIPPED`。

下一个 prompt 会展示最近一个被拒绝或还原的候选：它的差异、违反的策略、新的或位置不同的错误与失败，以及每个运行了却没有得出完整判决的关卡的摘要。使用 `inductive` 关卡时，契约文件必须通过子句文法（`LOOP_CONTRACT`）；在只剩证明关卡未通过、且其中包含 `inductive` 的轮次，修改其他任何文件都会在验证前被拒绝（`CONTRACTS_ONLY_ROUND`）；而当 `inductive` 关卡在修复会话开始时没有通过时，C 代码与会话开始时不同、且通过 `inductive` 关卡的候选会在验证后被拒绝（`INDUCTIVE_CODE_EDIT`）：它永远不会被接受或写回，其源文件留在 `repair/round-<n>/blocked-candidate/` 供人审查。修复衡量进展时，`inductive` 阶段的原因代码与失败一起计算。
