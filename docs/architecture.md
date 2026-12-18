# Lean C 架構

```
自然語言需求
   │  leanc spec draft（A. Specification Engine，產出「不受信任」草案）
   ▼
候選規格 drafts/<id>/spec.yaml + harness_draft.c + tests_draft.c   ← provenance.origin: ai-draft
   │  人工審查 → leanc spec approve（雜湊鎖定 + HMAC 簽章）
   ▼
已批准規格（spec + harness + 可信測試 + 介面標頭 鎖定）
   │  leanc generate（B. Code Generation Engine，只寫 sources.editable）
   ▼
C 原始碼 ──► I. Verification Controller ───────────────────────────────────────┐
              │ spec → C. 編譯 → 完整性 → D. 靜態分析 → E. Sanitizer → F. CBMC │
              ▼                                                                 │
           VerificationResult（狀態 + 每個關卡 + 診斷 + 反例）                    │
              │ 若為可修復的確定性失敗                                            │
              ▼                                                                 │
           G. Counterexample Analyzer → FailureReport                           │
              ▼                                                                 │
           H. Repair Agent（LLM 提案）→ 政策檢查 → 循環偵測 → 在快照中重新驗證 ──┘
              ▼
           J. Report Generator：run.json / verification.json / report.md / raw/ / logs/
```

## 分層與模組

`leanc` 依職責分成嚴格分層、無循環的套件。每個套件只能 import 下表「允許依賴」所列的套件；同一套件內的模組可以互相
import，但**模組**依賴圖必須無循環。`leanc` 內部的 import 一律寫在模組頂層（不在函式內延遲 import 來繞過循環）；
多個模組共用的東西移到需要它的最低層，不新增向上依賴或轉出（re-export）墊片。根模組 `leanc` 只提供 `__version__`。
分層定義在 `constraints.toml`（`[layers]` 即下表）；`python -m scripts.constraints` 與 `tests/test_architecture.py`（執行 `scripts/ruleset` 的每條規則）強制檢查分層歸屬與依賴、模組圖無循環、頂層與絕對 import、根模組不 import 套件內模組。「不新增轉出墊片」與「根模組只提供 `__version__`」是慣例，沒有對應的規則。

| 層 | 套件 | 模組 | 允許依賴 |
|---|---|---|---|
| L0 | `leanc/foundation` | `status`、`models`、`errors`、`hashing`、`redact`、`text`、`workspace`、`sandbox`、`runner` | （無） |
| L1 | `leanc/specs` | `compile_options`、`model`、`loader`、`approval` | foundation |
| L1 | `leanc/lang` | `c_lexer`、`cpp_lexer`、`lean_lexer`、`clang_ast`、`preprocessed_text` | foundation |
| L1 | `leanc/reports` | `json_report`、`markdown` | foundation |
| L2 | `leanc/rules` | `definitions`、`acsl`、`c_names`、`c_rules`、`cpp_rules`、`findings`、`predefined_macros`、`preprocessor`、`source`、`stack_checks`、`symbol_types`、`lean_rules`、`editable_definitions`、`c_symbols`、`iso_c_library`、`cbmc_library_models`、`glibc_names`、`system_spans`、`include_trace`、`unit_text`、`literal_prefixes`、`record_layout`、`record_census`、`line_control`、`tag_spellings` | foundation、specs、lang |
| L2 | `leanc/toolchain` | `tools`、`cxx`、`framac`、`lean`、`dwarfdump`、`environment`、`context` | foundation、specs |
| L2 | `leanc/llm` | `base`、`parsing`、`prompts`、`cpp_prompts`、`wp_prompts`、`mock`、`openai_compat`、`factory` | foundation、specs |
| L3 | `leanc/backends` | `clang`、`clang_diagnostics`、`flag_arity`、`analyzer`、`sarif`、`sanitizer`、`cbmc`、`counterexample`、`integrity`、`stack_check`、`termination`、`verifier_macros`、`wp`、`lean`、`approved_programs`、`c_interface`、`native_definitions`、`object_tools`、`dwarf_records`、`layout_dump` | foundation、specs、lang、rules、toolchain |
| L3 | `leanc/repair` | `constructs`、`patch`、`policy` | foundation、specs、lang、rules |
| L4 | `leanc/pipeline` | `controller`、`generation`、`repair_loop`、`doctor`、`config`、`commands` | foundation、specs、lang、rules、toolchain、reports、llm、backends、repair |
| L5 | `leanc/cli.py`、`leanc/__main__.py` | CLI（argparse）；`__main__` 只依賴 `cli` | 以上全部 |

各層內的分工：

* `foundation`：狀態與彙總規則、pydantic 資料模型、錯誤型別、雜湊、憑證遮蔽、工作區路徑防護、bwrap 沙箱、
  無 shell 的子行程執行（`runner`）。
* `lang`：詞法與 clang AST JSON 解析，不含任何規則。`c_lexer.CSource`（行接續、註解與字面值遮蔽、digraph、`#if 0` 區塊、行號對應）、
  `cpp_lexer.CppSource`（數字分隔符、raw string，再交給 C 前端）、`lean_lexer.LeanSource`、
  `clang_ast`（把 clang `-ast-dump=json` 解析為宣告與參照事實）、`preprocessed_text`（把前處理後文字中的註解換成空白，保留換行、長度與字面值）。
* `rules`：完整性關卡與修復政策共用的純函式信任規則（不呼叫任何工具）。`definitions`（檔案範圍函式定義、
  `is_trivial_body`；C、ACSL、C++ 規則與修復政策共用）→ `acsl`（ACSL 規則）→ `c_rules`（C 原始碼 / 前處理後 /
  section 規則、`nm` 輸出解析、標頭事實；`ALLOWED_IMPORTS` 與名稱集合在 `c_names`，C 與 C++ 規則共用）→ `cpp_rules`（C++ 規則、demangle、C++ 定義）→
  `source`（依語言分派的 `source_violations`）；`lean_rules`（Lean 證明檔規則與模組配置）；
  `c_symbols`（C 物件符號的定義 / 匯入規則與函式庫名稱分類，名稱來自 `iso_c_library`、`cbmc_library_models`、`glibc_names`）。
* `toolchain`：`tools`（`find_tool`、`tool_version` 等基本探測）→ `cxx`（clang++）、`framac`（Frama-C）、
  `lean`（Lean 4 + `leanchecker`）→ `environment`（`Toolchain`、`toolchain()`、`environment_info`）→
  `context`（`BackendContext`、`VerifyOptions`、執行目錄與快照）。
* `backends`：各關卡的執行器。`integrity` 只剩 C 與 C++ 的關卡執行器（`clang -E`、`nm`、`readelf`、`c++filt`），
  規則都在 `rules`；`counterexample` 解析 CBMC 反例。
* `repair`：補丁處理（`patch`）與修復 / 生成政策（`policy.check_candidate` / `check_generated`，以 `lang` 與 `rules` 實作）。
* `pipeline`：驗證控制器、程式碼與規格草案生成、修復迴圈、`leanc doctor`、專案設定。

## 元件對應

| 元件 | 模組 | 說明 |
|---|---|---|
| A. Specification Engine | `leanc/specs/model.py`、`loader.py`、`approval.py`、`leanc/pipeline/generation.py:draft_spec` | 規格 schema（pydantic，`extra="forbid"`）、YAML 重複鍵拒絕、語意雜湊、HMAC 簽章批准、版本規則、AI 草案 |
| A'. 批准審查畫面 | `leanc/pipeline/commands/spec.py`（`spec approve`、`spec review`）、`leanc/backends/approved_programs.py`、`leanc/rules/editable_definitions.py` | 只顯示：在暫存快照（只含受保護檔，每個可編輯路徑放 `#error` + `.error` 佔位檔）中以 `cbmc --show-symbol-table` 與 `clang -c` + `nm -P` 讀出已批准程式從可編輯程式碼取得的連結層名稱（依程式判斷只有可編輯程式碼能定義的名稱、原生驅動程式只以非強定義形式定義的名稱、harness 在 harness 檔以外定義的名稱）；以 `#include` 包含可編輯檔或讀不到的程式為 `NOT READ`；每步 30 秒、總計 120 秒；`--yes` 不執行工具；「完整」只表示每個指定的程式都已讀取 |
| B. Code Generation Engine | `leanc/pipeline/generation.py:generate_sources` | 只對已批准規格生成；輸出經 `check_generated` 政策檢查；只寫 editable 檔 |
| C. Compilation Engine | `leanc/backends/clang.py` | `clang -std=c17 -Wall -Wextra -Wpedantic -c`；診斷解析（檔案/行/欄/旗標）；warning 政策 |
| C'. Source Integrity（強制） | `leanc/backends/integrity.py`、`leanc/backends/c_interface.py`、`leanc/lang/clang_ast.py`、`leanc/rules/c_rules.py`、`leanc/rules/c_symbols.py`、`leanc/rules/iso_c_library.py`、`leanc/rules/cbmc_library_models.py`、`leanc/rules/glibc_names.py`（由 `scripts/glibc_names.py` 產生並檢查）、`leanc/rules/system_spans.py`、`source.py`、`definitions.py`、`leanc/backends/cbmc/harness_definitions.py` | 物件檔符號/匯入/section 檢查、前處理層級規則；確保所有工具看到同一份程式。可編輯程式碼只能定義目標函式，以及受保護標頭檔宣告的函式或物件，且絕不能是函式庫名稱，目標函式也不例外（C 函式庫清單、ISO C17、CBMC 5.95.1 模型及其內部輔助函式、clang 內建函式、harness、測試驅動程式或單元的系統標頭宣告、固定的 glibc 2.39 名稱清單（標頭宣告加上 `libc.so.6`、`libm.so.6`、`libresolv.so.2` 的預設版本匯出）），也不能在不同位置（檔案或行號不同）定義 harness 也定義的外部函式或物件（CBMC 關卡，`ERROR`；檔案與行號都相同的定義不會被發現，例如 harness 與可編輯程式碼都編譯的受保護標頭檔中的定義）。它可以呼叫允許清單中的函式庫函式、另一個可編輯檔案定義的函式、受保護標頭檔宣告的非函式庫且非保留名稱的函式，以及只由受保護標頭檔自己的巨集或 static inline 輔助函式呼叫的函式；後者也包括受保護標頭檔宣告的保留名稱（可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`）。只因受保護標頭檔宣告而被接受的專案 API 匯入，以及經由標頭巨集或輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），若沒有其他可編輯檔案定義，必須由每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義；`leanc/backends/native_definitions.py` 以 sanitizer 建置的編譯選項加 `-c` 編譯驅動程式並以 `nm -P` 讀取定義，失敗為 `ERROR`。它不能終止行程 |
| D. Static Analysis Engine | `leanc/backends/analyzer.py` | `clang --analyze --analyzer-output sarif`；SARIF 解析（含 code flow）；不支援時退回文字格式並記錄 |
| E. Runtime Verification Engine | `leanc/backends/sanitizer/` | ASan/UBSan/LSan 建置可信測試；在 bubblewrap 沙箱中逐案例執行；逾時/輸出/記憶體限制 |
| F. Formal Verification Engine | `leanc/backends/cbmc/` | CBMC 有界模型檢查；強制檢查類別；unwinding assertions；vacuity 探針；可選覆蓋率；逐一比對可編輯單元的 struct/union 佈局與 clang 的除錯資訊，並以另一次 clang 編譯的記錄清單核對除錯資訊是否列全（`record_layouts`、`symbol_records`、`leanc/backends/dwarf_records.py`、`leanc/backends/layout_dump.py`、`leanc/rules/record_layout.py`、`leanc/rules/record_census.py`）；佈局問題只會取代原本的 `PASS` |
| G. Counterexample Analyzer | `leanc/backends/counterexample/` | 失敗性質、位置、輸入值、呼叫堆疊、精簡 trace、指紋（fingerprint） |
| H. Repair Agent | `leanc/pipeline/repair_loop.py`、`leanc/repair/patch/`、`policy.py`、`leanc/llm/*` | 提案 → 補丁 → 政策 → 去重 → 快照驗證 → 改善判定 / 還原 |
| I. Verification Controller | `leanc/pipeline/controller.py` | 關卡順序、略過規則、狀態彙總 |
| J. Report Generator | `leanc/reports/json_report.py`、`leanc/reports/markdown/` | JSON 摘要、Markdown 報告（依偵測工具分組） |
| F'. Deductive Verification（V2） | `leanc/backends/wp/`、`leanc/rules/acsl.py`、`leanc/toolchain/framac.py` | Frama-C/WP：受保護標頭中的 ACSL 契約 + `-wp-rte` + smoke test；唯一能產生 `PROVED` 的關卡 |
| F''. Model Proofs（V2，可選） | `leanc/backends/lean/`、`leanc/rules/lean_rules.py`、`leanc/toolchain/lean.py` | Lean 4 kernel + `leanchecker` 檢查 AI 撰寫的模型證明；差分測試向量連結模型與 C |
| C++20（V2） | `leanc/toolchain/cxx.py`、`leanc/rules/cpp_rules/`、`leanc/lang/cpp_lexer.py`、`leanc/llm/cpp_prompts.py` | clang++ 編譯/分析/sanitizer；C++ 完整性規則；沒有形式化關卡 |
| 基礎設施 | `leanc/foundation/runner.py`、`sandbox.py`、`workspace.py`、`redact.py` | 無 shell 執行、rlimit、輸出上限、bwrap 沙箱、路徑穿越/符號連結防護、憑證遮蔽 |

## 資料流與快照

`generate`、`verify`、`repair`、`run` 在 `.leanc/runs/<run_id>/` 下寫 `run.json`、`report.md`、`leanc.log`（`spec draft` 也建立執行目錄並寫
`leanc.log`，只有之後以輸入錯誤中止時才另有 `run.json` 與 `report.md`；其餘指令不建立執行目錄）；每次驗證（初次驗證在
`verify/`，修復回合在 `repair/round-N/verify/`）建立：

```
snapshot/   ← 規格列出的檔案（editable + 受保護檔）的複本；工具只讀這裡
build/      ← 物件檔、SARIF、測試執行檔（沙箱預設只把 build/ 與 raw/ 掛載為可寫）
raw/        ← 原始機器可讀輸出（cbmc-verify.json、cbmc-vacuity.json、*.sarif）
logs/       ← 每次工具呼叫的 stdout/stderr（已遮蔽憑證）
verification.json / verification.md
```

批准檢查讀取的是 **snapshot** 中的受保護檔，因此「被檢查雜湊的位元組」就是「被驗證的位元組」，
避免 time-of-check/time-of-use 差異。修復回合在各自的 `repair/round-N/verify/` 快照中驗證候選碼，
工作區在迴圈期間不被修改；只有達到成功狀態，或在沒有 `cbmc` / `wp` 關卡的規格中所有必要關卡都通過（狀態仍為 `UNKNOWN`）的候選碼才會寫回，原檔備份在 `backup/before-writeback/`
（`generate --force` / `run --regenerate` 覆寫前的原檔在 `backup/before-generate/`；上述兩種候選碼一律另存於
`verified-candidate/`）。

## 關卡規則

1. `spec`：未批准 / 規格或受保護檔被改 / 簽章無效 / 回滾到被取代的版本 → `SPEC_UNAPPROVED`，其餘關卡不執行
   （`--check-unapproved` 可僅供參考地執行，但狀態仍為 `SPEC_UNAPPROVED`）。批准在每個形式化關卡（`cbmc`、`wp`、`lean`）之前與所有關卡之後
   會在快照上**再檢查一次**；驗證過程中受保護檔被改動 → `SPEC_UNAPPROVED`。
2. `compile` 失敗 → 其餘關卡 `SKIPPED`。`compile` 通過後**一定**執行 `integrity` 關卡（不在 `gates` 清單中、
   不能移除）。`sanitizer`、`cbmc`、`wp`、`lean` 只在 `integrity` 通過後執行；`integrity` 未通過或沒有執行
   （`gates` 不含 `compile`）時它們一律 `SKIPPED`（未經檢查的程式不會被執行、模型檢查或證明）。
   `integrity` 的 `FAIL` 得 `STATIC_ANALYSIS_WARNING`（工具名 `leanc-integrity`），`ERROR` 得 `TOOL_ERROR`，
   `TIMEOUT` 得 `TIMEOUT`；`static_analysis` 照常執行。
3. 除第 2 點外，其餘關卡互不阻擋（盡量蒐集資訊給修復代理），`--fail-fast` 可改變。
4. 彙總狀態取「最差」者；確定性缺陷優先於不確定結果（見 [status-semantics.md](status-semantics.md)）。
5. `VERIFIED_BOUNDED` 需要所有必要關卡通過 **且** 包含 `cbmc` 關卡。

## 擴充點

* 新後端：在 `leanc/backends/` 實作 `run_xxx(ctx: BackendContext) -> StageResult`，在 `leanc/pipeline/controller.py` 的 `_GATE_RUNNERS` 註冊，
  並在 `specs/model.py` 的 `GateName` 以及 `DEFAULT_V1_GATES`（規格的預設關卡）或 `OPT_IN_V2_GATES` 加入名稱（兩者組成控制器排序用的
  `GATE_ORDER`；不在其中的關卡會讓驗證以 `ValueError` 中止）。會執行或分析候選碼的關卡另加入 `controller.py` 的
  `GATES_ANALYSING_OR_EXECUTING_CANDIDATE_CODE`（只在 `integrity` 通過後執行），形式化關卡另加入 `FORMAL_GATES`（執行前再檢查批准）；
  後端未自行設定 `status` 時，關卡 `FAIL` 的狀態取自 `foundation/status.py` 的 `STATUS_OF_FAILED_STAGE`，沒有項目時為 `UNKNOWN`。
* 新 LLM provider：實作 `leanc.llm.base.LLMProvider`，在 `llm/factory.py` 註冊。
* V2 的實作範圍與 V3 方向見 [roadmap.md](roadmap.md)。
