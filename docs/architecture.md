# Lean C 架構

```
自然語言需求
   │  leanc spec draft（A. Specification Engine，產出「不受信任」草案）
   ▼
候選規格 drafts/<id>/spec.yaml + 介面標頭 + harness_draft.c + tests_draft.c   ← provenance.origin: ai-draft
   │  人工審查 → leanc spec approve（雜湊鎖定 + HMAC 簽章）
   ▼
已批准規格（spec + harness + 可信測試 + 介面標頭 鎖定）
   │  leanc generate（B. Code Generation Engine，只寫 sources.editable）
   ▼
C 原始碼 ──► I. Verification Controller ───────────────────────────────────────┐
              │ spec → C. 編譯 → 完整性 → D. 靜態分析 → E. Sanitizer → F. CBMC │
              │   →（opt-in）F'''. Inductive →（V2）F'. WP → F''. Lean         │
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
| L0 | `leanc/foundation` | `status`、`reasons`、`inductive_scope`、`models`、`errors`、`hashing`、`redact`、`text`、`workspace`、`sandbox`、`cpu_meter`、`stream_pump`、`runner`、`turns`、`run_ahead` | （無） |
| L1 | `leanc/specs` | `compile_options`、`unapplied_flags`、`model`、`loader`、`approval` | foundation |
| L1 | `leanc/lang` | `c_lexer`、`c_identifiers`、`c_expr_lexer`、`c_expr`、`cpp_lexer`、`lean_lexer`、`clang_ast`、`preprocessed_text` | foundation |
| L1 | `leanc/reports` | `json_report`、`markdown` | foundation |
| L2 | `leanc/rules` | `definitions`、`acsl`、`c_names`、`c_rules`、`cpp_rules`、`findings`、`predefined_macros`、`preprocessor`、`source`、`stack_checks`、`symbol_types`、`lean_rules`、`editable_definitions`、`loop_contracts`、`loop_sites`、`loop_fronts`、`loop_names`、`bit_field_writes`、`c_symbols`、`iso_c_library`、`cbmc_library_models`、`glibc_names`、`system_spans`、`include_trace`、`unit_text`、`project_tokens`、`number_literals`、`outside_macros`、`library_macros`、`literal_prefixes`、`c_text`、`extended_floats`、`typeof_operands`、`literal_escapes`、`front_end_words`、`record_layout`、`record_census`、`constant_sites`、`line_control`、`tag_spellings`、`clang_tree`、`array_sizes`、`array_lengths`、`variable_arrays`、`static_values`、`static_literals`、`decayed_arrays`、`atomic_built_ins`、`unnamed_bit_fields`、`asm_names`、`assembly`、`array_indexes`、`enum_operands`、`bit_field_operands`、`initialisers`、`overflow_builtins`、`float_conversions`、`unchecked_conversions`、`missing_checks`、`missing_returns`、`failing_ends`、`byte_flows`、`truth_values`、`inserted_checks`、`constant_values`、`float_quotients`、`float_updates`、`number_macros`、`narrow_steps`、`pointer_differences`、`object_lifetimes`、`ended_objects`、`address_reads`、`folded_literals`、`loop_exits`、`loop_headers`、`writable_literals`、`constant_objects`、`typeof_types`、`member_arrays`、`declared_types`、`union_owners`、`function_calls`、`union_arrays`、`named_arrays`、`pointer_sources`、`array_check_functions`、`array_flows`、`pointer_places`、`stored_pointers`、`stored_arrays`、`open_arrays`、`pointed_elements`、`address_values`、`direct_allocations`、`pointer_checks`、`pointer_stores`、`store_places`、`pointer_uses`、`pointer_bytes`、`cut_pointers`、`known_forms`、`reached_code`、`place_types`、`made_pointers`、`loose_pointers`、`still_pointers`、`whole_pointers`、`open_pointers`、`skipped_declarations`、`reused_tags`、`skipped_variables`、`recursive_calls`、`called_pointers`、`parameter_copies`、`unprototyped_calls`、`unused_functions`、`hidden_shifts`、`optional_checks`、`unit_view`、`harness_assumptions`、`harness_looks`、`assigned_conditions`、`mutants`、`clang_nodes`、`symbol_names`、`library_models`、`printf_formats`、`text_arguments`、`variable_arguments`、`argument_lists`、`loop_callees`、`unmodelled_c`、`memory_places`、`evaluation_order`、`order_checks`、`member_pointers`、`rte_gaps`、`dropped_checks`、`misread_annotations`、`frama_c_conversions`、`frama_c_library`、`frama_c_values` | foundation、specs、lang |
| L2 | `leanc/toolchain` | `tools`、`cxx`、`framac`、`lean`、`dwarfdump`、`cadical`、`environment`、`cprover`、`context` | foundation、specs |
| L2 | `leanc/llm` | `base`、`parsing`、`prompts`、`cpp_prompts`、`wp_prompts`、`inductive_prompts`、`mock`、`openai_compat`、`factory` | foundation、specs |
| L3 | `leanc/backends` | `clang`、`clang_diagnostics`、`flag_arity`、`analyzer`、`sarif`、`sanitizer`、`cbmc`、`counterexample`、`integrity`、`integrity_ahead`、`stack_check`、`syntax_trees`、`termination`、`verifier_macros`、`inductive`、`wp`、`lean`、`approved_programs`、`approved_view`、`switched_assertions`、`c_interface`、`native_definitions`、`object_tools`、`dwarf_records`、`layout_dump` | foundation、specs、lang、rules、toolchain |
| L3 | `leanc/repair` | `constructs`、`patch`、`policy`、`code_rules` | foundation、specs、lang、rules |
| L4 | `leanc/pipeline` | `controller`、`reason_codes`、`generation`、`repair_loop`、`write_back`、`freshness`、`repair_progress`、`repair_outlook`、`attempt_feedback`、`inductive_code_guard`、`strength`、`doctor`、`config`、`commands` | foundation、specs、lang、rules、toolchain、reports、llm、backends、repair |
| L5 | `leanc/cli.py`、`leanc/__main__.py` | CLI（argparse）；`__main__` 只依賴 `cli` | 以上全部 |

各層內的分工：

* `foundation`：狀態與彙總規則、pydantic 資料模型、錯誤型別、雜湊、憑證遮蔽、工作區路徑防護、bwrap 沙箱、
  無 shell 的子行程執行（`runner`）、同一關卡內彼此獨立的工具並行（`run_ahead`，結果依原本的順序取用；一次執行花很久時換一個命令重試，或與它輪流執行（`turns`）也在這裡）、原因代碼（`reasons`）與 `VERIFIED_INDUCTIVE` 的範圍文字（`inductive_scope`）。
* `lang`：詞法、clang AST JSON 解析，以及迴圈子句的白名單文法。`c_expr_lexer` / `c_expr`（契約子句：允許的記號與構造、拒絕的識別字與巨集名稱、
  解析成凍結的資料結構、呈現為完全加括號的文字）、`c_identifiers`（C 關鍵字、保留識別字）。`c_lexer.CSource`（行接續、註解與字面值遮蔽、digraph、`#if 0` 區塊、行號對應）、
  `cpp_lexer.CppSource`（數字分隔符、raw string，再交給 C 前端）、`lean_lexer.LeanSource`、
  `clang_ast`（把 clang `-ast-dump=json` 解析為宣告與參照事實）、`preprocessed_text`（把前處理後文字中的註解換成空白，保留換行、長度與字面值）。
* `rules`：完整性關卡與修復政策共用的純函式信任規則（不呼叫任何工具）。`definitions`（檔案範圍函式定義、
  `is_trivial_body`；C、ACSL、C++ 規則與修復政策共用）→ `acsl`（ACSL 規則）→ `c_rules`（C 原始碼 / 前處理後 /
  section 規則、`nm` 輸出解析、標頭事實；`ALLOWED_IMPORTS` 與名稱集合在 `c_names`，C 與 C++ 規則共用）→ `cpp_rules`（C++ 規則、demangle、C++ 定義）→
  `source`（依語言分派的 `source_violations`）；`lean_rules`（Lean 證明檔規則與模組配置）；`loop_contracts`（契約檔 schema 與子句
  檢查，規則 `LOOP_CONTRACT`）→ `loop_sites`（在 `cbmc --preprocess` 輸出中找契約的迴圈與函式入口，插入子句與探針，並把契約迴圈本體中的每個 `goto` 寫成 `{ ; goto out; }`）；
  `c_symbols`（C 物件符號的定義 / 匯入規則與函式庫名稱分類，名稱來自 `iso_c_library`、`cbmc_library_models`、`glibc_names`）。
* `toolchain`：`tools`（`find_tool`、`tool_version` 等基本探測）→ `cxx`（clang++）、`framac`（Frama-C）、
  `lean`（Lean 4 + `leanchecker`）→ `environment`（`Toolchain`、`toolchain()`、`environment_info`；也探測 `goto-cc`、
  `goto-instrument`）→ `cprover`（`TESTED_INDUCTIVE_CBMC` 版本鎖定，`cprover_pin`）、
  `context`（`BackendContext`、`VerifyOptions`、執行目錄與快照）。
* `backends`：各關卡的執行器。`integrity` 只剩 C 與 C++ 的關卡執行器（`clang -E`、`nm`、`readelf`、`c++filt`），
  規則都在 `rules`；`counterexample` 解析 CBMC 反例。
* `backends/inductive`（opt-in 的 `inductive` 關卡，`run_inductive`）：`preprocess`（每個可編輯單元、harness 兩次（有無
  `-DLEANC_VACUITY_CHECK`）與複製模型的 `cbmc --preprocess`）→ `harness_calls`（harness 結構：`main()`、claimed 呼叫、假設、路徑終止
  名稱、`leanc_` 名稱；harness 副本的插裝：claimed 呼叫計數斷言、假設檢查、返回探針、`free((void *)0)` 錨點）、`harness_narrowing`
  （`main()` 出口規則、呼叫前寫入規則）、`harness_implicit_int`（harness 兩份前處理文字在插入之前的 gcc 隱式 int 檢查）、`harness_text`（harness 的專案文字與 `clang -E` 的比較，共用 `backends/cbmc/text_agreement`）、`harness_operands`（所有文字檢查之後，harness 列舉運算元、列舉常數與位元欄位值的明確轉換）、`line_markers`（每個可編輯單元與 harness 的前處理文字中，行標記名稱不指向檔案的文字、前處理器不會寫出的 `#` 形式，以及 `#pragma CPROVER` 行）、`cbmc_only_words`（每個可編輯單元與 harness 的前處理文字中，CBMC 讀作關鍵字或默默丟棄、而 gcc 讀作一般名稱的詞，以及 CBMC 以不同大小、對齊或精度處理的型別字詞）、`editable_entry`（可編輯函式入口檢查、harness 引入可編輯檔）、`editable_objects`（harness
  讀取 DFCC 保留初始值的可編輯物件）、`annotation`（契約 ↔ 迴圈位置、claimed 函式入口、verify / vacuity 文字；迴圈前的文字在 `rules/loop_fronts`，連結前的改名在 `rules/loop_names`，兩種意義的型別名稱在 `type_names`，跨位元組的位元欄位在 `rules/bit_field_writes`）→ `link`、`program`
  （`goto-cc --verbosity 2`，可信單元先、可編輯單元後；連結前比對各單元符號表中可信單元與可編輯單元都定義的名稱，並拒絕定義位置不指向任何檔案、又不是 CBMC 內建物件的定義；未宣告函式）、`symbols`（連結後符號表：可信符號綁定、`$link` 重新命名、
  `leanc_` 名稱、claimed 函式與 `main`、回傳型別）、`library_calls`（拒絕沒有模型能回答的函式庫呼叫）、`loop_state`（DFCC 不檢查也不遺忘的迴圈狀態）、`loops`（`--dfcc main --apply-loop-contracts`、`--show-loops`、殘留迴圈）、`linked_program`（DFCC 開始前的程式：緊接迴圈的條件跳躍、多於宣告的引數）→
  `linking`（由文字編譯並連結出程式：可信單元、各可編輯單元的順序與共用型別、函式庫模型、DFCC）→ `build`（讀取與檢查檔案，verify 與 vacuity 兩個程式）→ `steps`（工具執行、限制、逾時）、`lost_accesses` 與 `stand_ins`（verify 之前：CBMC 送到替身物件的寫入與重複讀取）、`runs`（cbmc argv：強制檢查、unwind）、`checks`（harness
  規則斷言、無法判定的性質、harness 斷言數量）、`evidence`（契約 ↔ CBMC 迴圈與五個迴圈類別）、`bounded_look`（即將通過時，不帶契約的有界執行）、`remedies`（失敗性質的解決辦法文字）、`assigned_ranges`（`__CPROVER_object_upto` 範圍的完整性檢查）、`findings`（原因代碼、kind
  `unproved`）、`probes`（vacuity 探針判定）、`scope`（範圍敘述與 `details.scope`）、`problems`（建置問題 → 結果）→ `gate`。
* `repair`：補丁處理（`patch`）與修復 / 生成政策（`policy.check_candidate` / `check_generated`，以 `lang` 與 `rules` 實作）；
  `code_rules` 把同一份規則表與可呼叫的函式庫函式轉成生成與修復 prompt 的規則清單（只限 C，由 `pipeline` 放進請求）。
* `pipeline`：驗證控制器、原因代碼（`reason_codes`：由階段資料導出 `VerificationResult.reason_codes`）、程式碼與規格草案生成、
  修復迴圈（`repair_loop`）、候選碼的改善判定（`repair_progress`）、提早停止（`repair_outlook`）、回合紀錄與給下一個
  prompt 的回饋（`attempt_feedback`：最近一個被拒絕或還原的候選碼的差異、政策違規、新的或位置不同的錯誤與失敗、執行了卻沒有完整判決的關卡摘要）、
  inductive 防護（`inductive_code_guard`：`INDUCTIVE_CODE_EDIT`）、`leanc doctor`、專案設定。

## 元件對應

| 元件 | 模組 | 說明 |
|---|---|---|
| A. Specification Engine | `leanc/specs/model.py`、`loader.py`、`approval.py`、`leanc/pipeline/generation.py:draft_spec` | 規格 schema（pydantic，`extra="forbid"`）、YAML 重複鍵拒絕、語意雜湊、HMAC 簽章批准、版本規則、AI 草案 |
| A'. 批准審查畫面 | `leanc/pipeline/commands/spec.py`（`spec approve`、`spec review`）、`leanc/backends/approved_programs.py`、`leanc/rules/editable_definitions.py` | 只顯示：在暫存快照（只含受保護檔，每個可編輯路徑放 `#error` + `.error` 佔位檔）中以 `cbmc --show-symbol-table` 與 `clang -c` + `nm` 讀出已批准程式從可編輯程式碼取得的連結層名稱（依程式判斷只有可編輯程式碼能定義的名稱、原生驅動程式只以非強定義形式定義的名稱、harness 在 harness 檔以外定義的名稱）；以 `#include` 包含可編輯檔或讀不到的程式為 `NOT READ`；每步 30 秒、總計 120 秒；`--yes` 不執行工具；「完整」只表示每個指定的程式都已讀取；inductive harness 從不讀取，永遠是 `NOT READ`（有 `inductive` 區段的 spec 的列表永遠不完整） |
| A''. 規格強度的證據 | `leanc/pipeline/strength.py`、`leanc/pipeline/commands/strength.py`（`spec strength`）、`leanc/rules/mutants.py` | 只提供證據（C 規格）：對已通過的可編輯函式本體逐一做一處小改動，丟棄不能編譯或 `-O2` 目的檔不變的改動，其餘以 `verify(candidate=...)` 依序判定（不用執行緒），每個執行目錄判定後即刪除；結果寫入 `.leanc/runs/strength-*/strength.json`，不影響任何判定或批准 |
| B. Code Generation Engine | `leanc/pipeline/generation.py:generate_sources` | 只對已批准規格生成；輸出經 `check_generated` 政策檢查；被拒絕的回答連同違規送回模型（最多 3 次回答，無法解析的回答只重試一次，重複的回答即結束），每次回答都經同一檢查；只寫 editable 檔 |
| C. Compilation Engine | `leanc/backends/clang.py` | `clang -std=c17 -Wall -Wextra -Wpedantic -c`；診斷解析（檔案/行/欄/旗標）；warning 政策 |
| C'. Source Integrity（強制） | `leanc/backends/integrity.py`、`leanc/backends/c_interface.py`、`leanc/lang/clang_ast.py`、`leanc/rules/c_rules.py`、`leanc/rules/c_symbols.py`、`leanc/rules/iso_c_library.py`、`leanc/rules/cbmc_library_models.py`、`leanc/rules/glibc_names.py`（由 `scripts/glibc_names.py` 產生並檢查）、`leanc/rules/system_spans.py`、`source.py`、`definitions.py`、`leanc/backends/cbmc/harness_definitions.py`、`shared_definitions.py`、`link_order.py`、`shared_types.py`、`leanc/backends/approved_view.py` | 物件檔符號/匯入/section 檢查、前處理層級規則；確保所有工具看到同一份程式。可編輯程式碼只能定義目標函式，以及受保護標頭檔宣告的函式或物件，且絕不能是函式庫名稱，目標函式也不例外（C 函式庫清單、ISO C17、CBMC 5.95.1 模型及其內部輔助函式、clang 內建函式、harness、inductive harness、測試驅動程式或單元的系統標頭宣告、固定的 glibc 2.39 名稱清單（標頭宣告加上 `libc.so.6`、`libm.so.6`、`libresolv.so.2` 的預設版本匯出）），也不能在不同位置（檔案或行號不同）定義 harness 也定義的外部函式或物件（CBMC 關卡，`ERROR`；檔案與行號都相同的定義，例如兩者都編譯的受保護標頭檔中的定義，則比較其型別與值，不同時關卡不會通過）。它可以呼叫允許清單中的函式庫函式、另一個可編輯檔案定義的函式、受保護標頭檔宣告的非函式庫且非保留名稱的函式，以及只由受保護標頭檔自己的巨集或 static inline 輔助函式呼叫的函式；後者也包括受保護標頭檔宣告的保留名稱（可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`）。只因受保護標頭檔宣告而被接受的專案 API 匯入，以及經由標頭巨集或輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），若沒有其他可編輯檔案定義，必須由每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義；`leanc/backends/native_definitions.py` 以 sanitizer 建置的編譯選項加 `-c` 編譯驅動程式並以 `nm` 讀取定義，失敗為 `ERROR`。可編輯程式碼也不能定義驅動程式以弱符號或 common 符號定義的名稱。它不能終止行程 |
| D. Static Analysis Engine | `leanc/backends/analyzer.py` | `clang --analyze --analyzer-output sarif`；SARIF 解析（含 code flow）；不支援時退回文字格式並記錄 |
| E. Runtime Verification Engine | `leanc/backends/sanitizer/` | ASan/UBSan/LSan 建置可信測試；在 bubblewrap 沙箱中逐案例執行；全部通過後再以 compile 關卡的目的檔（專案自己的建置，沒有 sanitizer）執行一次；逾時/輸出/記憶體限制；結束碼不符的失敗說明附上程式 stderr 的最後幾行（受測程式碼也能寫入，只供參考）。通過之前以 GNU ld 的連結對映確認驅動程式仍使用自己的定義（`link_evidence.py`、`driver_program.py`，Lean 測試向量共用）；`NDEBUG` 不使驅動程式的 `assert` 失效（`driver_assertions.py`） |
| F. Formal Verification Engine | `leanc/backends/cbmc/` | CBMC 有界模型檢查；強制檢查類別；unwinding assertions；vacuity 探針；通過時列出沒有任何執行到達的程式碼（只作揭露，除非其中有目標函式：`target_entry`），並把 CBMC 選出的輸入與它們改動過的副本放到編譯後的程式中重放（`native_replay`、`replay_inputs`、`replay_request`、`replay_harness`、`leanc/data/runtime/harness_replay.c`、`harness_replay_comparisons.h`（由程式所做的比較選出輸入）；只會取代原本的 `PASS`），最後要求其中執行到底的一部分連同 harness 看得到的數值也存在於 CBMC 的公式中（`native_paths`、`leanc/rules/harness_looks.py`；編譯後的程式自己沒有規定的數值不比較，`leanc/data/runtime/harness_replay_moves.c`）；逐一比對可編輯單元的 struct/union 佈局與 clang 的除錯資訊，並以另一次 clang 編譯的記錄清單核對除錯資訊是否列全（`record_layouts`、`symbol_records`、`leanc/backends/dwarf_records.py`、`leanc/backends/layout_dump.py`、`leanc/rules/record_layout.py`、`leanc/rules/record_census.py`）；以 `--show-points-to-sets` 找出 CBMC 不知道指向哪個物件的指標（`unknown_pointers`），並在每次存取前加上檢查再驗證一次（`known_objects`、`leanc/rules/pointer_uses.py`、`leanc/data/runtime/known_object.c`）；從 CBMC 方程式的位元組寫入（`--show-byte-ops`）找出從一個成員中間寫到後一個成員而遺失位元組的寫入（`lost_stores`），有的話以精確的寫入再驗證一次（`exact_stores`、`leanc/rules/pointer_stores.py`）；檢查函式庫函式與指標讀寫的範圍是否留在指標所來自的成員陣列內，也經由參數與函式傳回值（`leanc/rules/named_arrays.py`、`leanc/rules/array_flows.py`、`leanc/rules/pointed_elements.py`、`leanc/data/runtime/array_checks.c`）；逐記號比較 clang 與 CBMC 讀到的專案文字，不同時比較 clang 對兩份文字的程式碼（`text_agreement`、`leanc/rules/project_tokens.py`）；在 CBMC 讀到的文字中尋找兩個前端讀法不同的字（`front_end_words`、`leanc/rules/front_end_words.py`）；證明 CBMC 收不到的 `compile.flags` 選項不改變所檢查的程式（`flag_effects`、`leanc/specs/unapplied_flags.py`）；程式呼叫而 CBMC 模型漏掉結果的函式庫函式改由自己的模型回答，`memcpy`、`memmove`、`memset` 寫入 CBMC 會漏掉的位元組，沒有模型能回答的呼叫拒絕（`library_models`、`object_sizes`、`function_references`、`leanc/rules/library_models.py`、`leanc/data/runtime/library_models.c`；`inductive` 關卡共用，並取代 DFCC 對迴圈 `assigns` 範圍的 havoc）；大小不是常數的堆積區塊使第一次執行太久或用盡記憶體時，找出實際出現的大小，改為每種大小各一個區塊（`listed_blocks`、`block_size_search`）；可能給出結論的三種執行（第一次、精確的寫入、指標檢查，後者取代前者）只由同一處開始並讀取結果（`verdict_runs`；每一種嘗試哪些區塊、哪些迴圈界限、按什麼順序、合計用多少時間也只寫在那裡），每次執行前決定 `calloc` 區塊的零能否保持已知（`known_zeros`）；含有 CBMC 可能讀法不同的列舉或位元欄位的單元先加上明確轉換再交給 CBMC，CBMC 漏掉的檢查（陣列索引、浮點值到整數的轉換、可能捨入錯誤的除法、`_Bool` 的位元組、寫入字串常值、規格要求的類別、求值順序未定的兩個位置是否相遇）加入文字，離開區塊的 `goto`、`do` 迴圈、指標的相等比較與成員陣列的存取改寫成 CBMC 算得對的形式，跳過宣告的 `goto`、保留的傳回值、讀法不同的 union 初始值、溢位內建函式、當作數使用的位址、看不到參數型別的呼叫與可變長度陣列大小中的程式碼則拒絕；陣列在讀到程式碼時還沒有長度的，先把檔案或其他檔案給出的長度寫入宣告（`operand_conversions`、`insertions` 與它匯入的 `leanc/rules` 模組）；佈局、運算元或選項問題只會取代原本的 `PASS`；在執行旁邊尋找更小的迴圈界限，並只採用自己證明了展開斷言的執行（`loop_bounds`、`bounded_runs`；觸及上限時的建議在 `loop_remedies`）；SAT 求解器卡住時改由 CaDiCaL 回答（`second_solver`，`inductive` 關卡共用）；通過之前最後核對專案文字中每個 `sizeof`、`_Alignof`、`offsetof` 的值在 clang 與 CBMC 中相同（`constant_agreement`、`leanc/rules/constant_sites.py`）；在 clang 的語法樹上尋找結果取決於 C 未規定的求值順序的運算式（`evaluation_order`、`leanc/backends/syntax_trees.py`、`leanc/rules/evaluation_order.py`），以及代表其他符號的名稱（`symbol_names`、`leanc/rules/symbol_names.py`） |
| G. Counterexample Analyzer | `leanc/backends/counterexample/` | 失敗性質、位置、輸入值、呼叫堆疊、精簡 trace、指紋（fingerprint） |
| H. Repair Agent | `leanc/pipeline/repair_loop.py`、`repair_progress.py`、`repair_outlook.py`、`attempt_feedback.py`、`leanc/repair/patch/`、`policy.py`、`leanc/llm/*` | 提案 → 補丁 → 政策 → 去重 → 快照驗證 → 改善判定 / 還原 |
| I. Verification Controller | `leanc/pipeline/controller.py` | 關卡順序、略過規則、狀態彙總 |
| J. Report Generator | `leanc/reports/json_report.py`、`leanc/reports/markdown/` | JSON 摘要、Markdown 報告（依偵測工具分組） |
| F'. Deductive Verification（V2） | `leanc/backends/wp/`、`leanc/rules/acsl.py`、`leanc/rules/unmodelled_c.py`、`leanc/rules/evaluation_order.py`、`leanc/rules/member_pointers.py`、`leanc/rules/symbol_names.py`、`leanc/rules/frama_c_values.py`、`leanc/rules/frama_c_conversions.py`、`leanc/rules/dropped_checks.py`、`leanc/rules/loop_headers.py`、`leanc/rules/misread_annotations.py`、`leanc/rules/frama_c_library.py`、`leanc/data/wp/leanc_corrections.ml`、`leanc/toolchain/framac.py` | Frama-C/WP：受保護標頭中的 ACSL 契約 + `-wp-rte` + smoke test；以載入的 OCaml 模組更正 WP 的化簡規則；拒絕 WP 模型不涵蓋的程式碼；PASS 之前以測試案例與自動產生的呼叫核對證明與編譯後的程式（`contract_replay`）；唯一能產生 `PROVED` 的關卡 |
| F''. Model Proofs（V2，可選） | `leanc/backends/lean/`、`leanc/rules/lean_rules.py`、`leanc/toolchain/lean.py` | Lean 4 kernel + `leanchecker` 檢查 AI 撰寫的模型證明，PASS 之前由第二個 kernel 重查（`second_kernel.py`：`leanexport` → `con-ron`），PASS 之後列出前提互相矛盾的定理（`vacuity.py`）；差分測試向量連結模型與 C |
| F'''. Inductive Verification（opt-in） | `leanc/backends/inductive/`、`leanc/rules/loop_contracts.py`、`loop_sites.py`、`leanc/lang/c_expr.py`、`leanc/toolchain/cprover.py`、`leanc/data/runtime/inductive_models.c` | CBMC 5.95.1 的 DFCC 迴圈契約：受保護的 inductive harness、可編輯的契約檔、先可信後可編輯的連結與符號表檢查、殘留迴圈、五個迴圈類別、函式 / 迴圈 / 返回探針、只用強制檢查；將要通過時最後也把它的 harness 做一次原生重放（`leanc/backends/cbmc/native_replay.py`）；唯一能產生 `VERIFIED_INDUCTIVE` 的關卡，從不產生 `PROVED`、從不回報反例 |
| C++20（V2） | `leanc/toolchain/cxx.py`、`leanc/rules/cpp_rules/`、`leanc/lang/cpp_lexer.py`、`leanc/llm/cpp_prompts.py` | clang++ 編譯/分析/sanitizer；C++ 完整性規則；沒有形式化關卡 |
| 基礎設施 | `leanc/foundation/runner.py`、`sandbox.py`、`workspace.py`、`redact.py` | 無 shell 執行、rlimit、輸出上限、bwrap 沙箱、路徑穿越/符號連結防護、憑證遮蔽 |

## 資料流與快照

`generate`、`verify`、`repair`、`run` 在 `.leanc/runs/<run_id>/` 下寫 `run.json`、`report.md`、`leanc.log`（`spec draft` 也建立執行目錄並寫
`leanc.log`，只有之後以輸入錯誤中止時才另有 `run.json` 與 `report.md`；`spec strength` 只建立 `.leanc/runs/strength-*/`，內有 `leanc.log` 與
`strength.json`，從不寫 `run.json`；其餘指令不建立執行目錄）；每次驗證（初次驗證在
`verify/`，修復回合在 `repair/round-N/verify/`）建立：

```
snapshot/   ← 規格列出的檔案（editable + 受保護檔）的複本；工具只讀這裡（與 approved/）
approved/   ← 只有受保護檔的複本；在此再讀一次 harness 與驅動程式，結果必須相同，關卡才會通過
build/      ← 物件檔、SARIF、測試執行檔（沙箱預設只把 build/ 與 raw/ 掛載為可寫）
raw/        ← 原始機器可讀輸出（cbmc-verify.json、cbmc-stores.json、cbmc-pointers.json、cbmc-vacuity.json、cbmc-sliced.json、cbmc-paths.json、cbmc-coverage.json、inductive-verify.json、inductive-vacuity.json、*.sarif）
logs/       ← 工具呼叫的 stdout/stderr（已遮蔽憑證）；CBMC 的結果只在 raw/，clang 的語法樹與 cbmc 關卡的符號表不保存
verification.json / verification.md
```

批准檢查讀取的是 **snapshot** 中的受保護檔，因此「被檢查雜湊的位元組」就是「被驗證的位元組」，
避免 time-of-check/time-of-use 差異。修復回合在各自的 `repair/round-N/verify/` 快照中驗證候選碼，
工作區在迴圈期間不被修改；只有達到成功狀態，或在沒有 `cbmc` / `wp` 關卡的規格中所有必要關卡都通過（狀態仍為 `UNKNOWN`）的候選碼才會寫回，而且只在每個可編輯檔仍是初次驗證讀到的位元組時寫回（否則不寫任何檔案），原檔備份在 `backup/before-writeback/`
（`generate --force` / `run --regenerate` 覆寫前的原檔在 `backup/before-generate/`；上述兩種候選碼一律另存於
`verified-candidate/`）。記錄成功之前，規格與它所列的每個檔案還會與工作區比較一次；不同時狀態改為 `UNKNOWN`
（見 [status-semantics.md](status-semantics.md) 的「執行期間工作區被修改」）。

## 關卡規則

1. `spec`：未批准 / 規格或受保護檔被改 / 簽章無效 / 回滾到被取代的版本 → `SPEC_UNAPPROVED`，其餘關卡不執行
   （`--check-unapproved` 可僅供參考地執行，但狀態仍為 `SPEC_UNAPPROVED`）。批准在每個形式化關卡（`cbmc`、`inductive`、`wp`、`lean`）之前與所有關卡之後
   會在快照上**再檢查一次**；驗證過程中受保護檔被改動 → `SPEC_UNAPPROVED`。
2. `compile` 失敗 → 其餘關卡 `SKIPPED`。`compile` 通過後**一定**執行 `integrity` 關卡（不在 `gates` 清單中、
   不能移除）。`sanitizer`、`cbmc`、`inductive`、`wp`、`lean` 只在 `integrity` 通過後執行；`integrity` 未通過或沒有執行
   （`gates` 不含 `compile`）時它們一律 `SKIPPED`（未經檢查的程式不會被執行、模型檢查或證明）。
   `integrity` 的 `FAIL` 得 `STATIC_ANALYSIS_WARNING`（工具名 `leanc-integrity`），`ERROR` 得 `TOOL_ERROR`，
   `TIMEOUT` 得 `TIMEOUT`；`static_analysis` 照常執行。
3. 除第 2 點外，其餘關卡互不阻擋（盡量蒐集資訊給修復代理），`--fail-fast` 可改變。修復回合另有提早停止：每個關卡執行後，
   若剩下的關卡不論結果如何都無法讓候選碼成為改善（以改善判定本身對每種最佳結果試算，`repair_outlook`），它們就是 `SKIPPED`。
   一般的 `verify` 與修復前的第一次驗證不受影響。
4. 彙總狀態取「最差」者；確定性缺陷優先於不確定結果（見 [status-semantics.md](status-semantics.md)）。
5. `VERIFIED_BOUNDED` 需要所有必要關卡通過 **且** 包含 `cbmc` 關卡。
6. `VERIFIED_INDUCTIVE` 另外需要必要的 `inductive` 關卡 PASS（規格驗證器要求它與 `cbmc` 一起列出）；必要的 `wp` 關卡也 PASS 時
   仍為 `PROVED`。`inductive` 關卡在 `cbmc` 之後執行，從不 FAIL（失敗都是 kind `unproved`），未通過時結果最好是 `UNKNOWN`。

## 擴充點

* 新後端：在 `leanc/backends/` 實作 `run_xxx(ctx: BackendContext) -> StageResult`，在 `leanc/pipeline/controller.py` 的 `_GATE_RUNNERS` 註冊，
  並在 `specs/model.py` 的 `GateName` 以及 `DEFAULT_V1_GATES`（規格的預設關卡）或 `OPT_IN_V2_GATES` 加入名稱（它們與 `INDUCTIVE_GATE`
  依序組成控制器排序用的 `GATE_ORDER`；不在其中的關卡會讓驗證以 `ValueError` 中止）。會執行或分析候選碼的關卡另加入 `controller.py` 的
  `GATES_ANALYSING_OR_EXECUTING_CANDIDATE_CODE`（只在 `integrity` 通過後執行），形式化關卡另加入 `FORMAL_GATES`（執行前再檢查批准）；
  後端未自行設定 `status` 時，關卡 `FAIL` 的狀態取自 `foundation/status.py` 的 `STATUS_OF_FAILED_STAGE`，沒有項目時為 `UNKNOWN`。
  後端可以在 `details["reason_codes"]` 提供自己的原因代碼（`StageReasonCode`，`inductive` 關卡就是這樣），否則由
  `pipeline/reason_codes.py` 從階段資料導出。新的可選規格區段加入 `specs/loader.py` 的
  `SECTIONS_ABSENT_FROM_CANONICAL_FORM_WHEN_UNSET`，沒有該區段的既有規格雜湊才不會改變。
* 新 LLM provider：實作 `leanc.llm.base.LLMProvider`，在 `llm/factory.py` 註冊。
* V2 的實作範圍與 V3 方向見 [roadmap.md](roadmap.md)。
