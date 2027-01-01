# 規格格式（`leanc_spec: 1`）

規格是 YAML（或 JSON）檔。所有路徑都相對於**專案根目錄**（最近的含 `leanc.yaml` 的上層目錄，
否則為規格檔所在目錄），且不得為絕對路徑、不得含 `..`、不得為符號連結。未知欄位與重複鍵一律拒絕。
完整範例：[`examples/safe_array_get/spec.yaml`](../examples/safe_array_get/spec.yaml)。

```yaml
leanc_spec: 1                       # schema 版本
spec_id: safe-array-get             # ^[a-z0-9][a-z0-9._-]{0,63}$
version: 1                          # 內容改變後重新批准時必須遞增
title: Safe integer array read
requirement: |                      # 原始自然語言需求（僅供參考，不被任何驗證器使用）
  實作一個安全的整數陣列讀取函式……
language: {name: c, standard: c17}  # c17 | c11 | c99

target:                             # 待驗證函式的介面
  function: safe_array_get
  signature: "int safe_array_get(const int *arr, size_t len, size_t idx, int *out)"
  params:   [{name: arr, type: "const int *", description: "..."}]
  returns:
    type: int
    values: [{value: "SAFE_ARRAY_OK (0)", meaning: "..."}]   # 建議列出所有回傳狀態（只用於 LLM 提示；驗證器不檢查）

contract:                           # preconditions / postconditions / frame 供人閱讀（證明義務寫在 harness 中）；safety[].checks 會加入 CBMC 檢查
  preconditions:  [{id: PRE1, text: "...", c_expr: "len <= MAX_LEN"}]
  postconditions: [{id: POST1, text: "..."}]
  safety:         [{id: SAFE1, text: "no out-of-bounds access", checks: [bounds, pointer]}]
  frame:          ["arr[0..len) is never modified"]

sources:
  editable: [src/safe_array.c]      # 生成 / 修復可以寫的檔案（只能是 .c）
  headers:  [include/safe_array.h]  # 受保護的介面標頭
  include_dirs: [include]

compile:
  compiler: clang
  flags: [-Wall, -Wextra, -Wpedantic]
  defines: []                       # 例如 ["WIDTH=8"]；cbmc 關卡（與 spec review 讀取 harness 時）只接受字母、數字、_ @ % + = : , . / - ~ 與空格，不能寫 (4 * 2)
  warnings_policy: report           # report | block（block：有 warning 即 COMPILE_ERROR）
  timeout_s: 60

static_analysis:
  policy: block                     # block：有發現即 STATIC_ANALYSIS_WARNING；report：僅記錄
  extra_checkers: []                # 例如 [alpha.security.ArrayBoundV2]
  timeout_s: 120

tests:                              # 可信測試（受保護）
  driver: tests/test_safe_array_get.c   # 含 main(argc, argv)，依 argv[1] 執行案例
  cases:
    - {name: normal, args: [normal], expect_exit: 0}
    - {name: echo, args: [echo], stdin: "abc", expect_stdout: "abc"}
  sanitizers: [address, undefined, leak]
  timeout_s: 10                     # 每個案例；`compile.flags` 沒有最佳化等級時，在專案自己的建置中為六倍
  memory_mb: 1024                   # ASan hard_rss_limit_mb；在沒有 sanitizer 的專案建置中是位址空間的上限
  max_output_bytes: 1048576

verification:                       # CBMC
  harness: harness/safe_array_get_harness.c   # 受保護
  checks: [unsigned-overflow, conversion]     # 額外檢查（強制檢查永遠開啟，見下）
  unwind: 9
  unwindset: {}                     # 例如 {"sum_array.0": 17}（迴圈 0 最多跑 16 次）、{"walk": 3}（函式最多自我呼叫 3 層）
  input_bounds:                     # 記錄用：原樣寫入報告；沒有工具拿它與 harness 比對，實際輸入由 harness 決定
    - {name: len, min: "0", max: "8"}
  malloc_may_fail: false            # true：malloc 可回傳 NULL（不能與 inductive 關卡一起使用）
  object_bits: null                 # 指標中用來區分物件的位元數；null：CBMC 預設 8（最多 256 個物件，字串常值也算）
  vacuity_check: true               # false → 結果只能是 UNKNOWN
  coverage: false                   # true：--cover location 執行不縮短時限，並逐檔列出覆蓋數與未覆蓋行
  timeout_s: 300                    # cbmc 與 inductive 關卡每次工具執行的 CPU 秒數（見下）
  memory_mb: 4096

gates: [compile, static_analysis, sanitizer, cbmc]   # 必要驗證關卡；沒有 cbmc 也沒有 wp 時最多 UNKNOWN；opt-in 的 inductive 見下文
repair: {max_rounds: 5, max_changed_lines: 200}
provenance: {origin: human}         # human | ai-draft（AI 草案）
```

名稱欄位必須整串符合各自的格式，結尾的換行也算不符合：`target.function` 與 `inductive.functions`（C 識別字）、
`verification.unwindset` 的鍵（`函式.N` 是迴圈，只寫函式名稱是遞迴；`f.00` 這種寫法 CBMC 會默默忽略，所以拒絕）、`wp.provers`、`lean.theorems` 的 `statement` / `proof`（Lean 名稱）在載入規格時拒絕；
`static_analysis.extra_checkers` 在 `static_analysis` 關卡執行分析器之前拒絕（`ERROR`）。已知例外：`spec_id`、
`target.params[].name` 與 `leanc spec draft --id` 目前仍接受結尾的一個換行（不影響任何關卡的判定；是否收緊由專案負責人決定）。

`verification.timeout_s` 乘上 `--timeout-scale` 後以 CPU 秒計（不足一秒進位），適用於 `cbmc` 與 `inductive` 關卡的每一次工具執行
（cbmc、goto-cc、goto-instrument、gcc、clang），所以在忙碌的機器上等待其他程式不會用掉時限。牆鐘上限是它的四倍；從關卡開始算起過了八倍之後，每次執行只剩
一倍（牆鐘）。觸及任一上限都是 `TIMEOUT`，訊息寫明是 CPU 時間還是牆鐘時間；觸及上限時若還有其他工具同時執行（`--jobs`），會先單獨以完整上限重跑一次。
其他關卡的 `timeout_s` 是牆鐘時間。

CBMC 內建的 SAT 求解器在一次呼叫中花很久時（用掉的 CPU 時間超過 10 秒加上該次執行在這次呼叫之前所用時間的 10 倍，而且這時還沒有到 `timeout_s`），
CaDiCaL（`LEANC_CADICAL`）與它輪流執行：該次執行被暫停，同一個 CBMC 指令改用 CaDiCaL，直到用掉被暫停者兩倍的 CPU 時間（CBMC、shell 與 CaDiCaL 合計），
然後換被暫停的執行，直到用掉另一方的兩倍，如此交替，直到其中一個給出回答。兩者各有完整的 `timeout_s`，所以一次 `TIMEOUT` 最多要花兩倍的時間；
已做的工作不會丟掉，而且兩者的記憶體合計不超過 `memory_mb`：暫停中的執行佔多少，另一方就只能用剩下的一半（CBMC 與 CaDiCaL 各自計算）。
沒有沙箱，或該次執行已佔用超過 `memory_mb` 的五分之一時，不暫停：它繼續到 10 秒加上 40 倍，然後被停下，改用 CaDiCaL 在 `timeout_s` 剩下的時間內重跑
（記憶體上限各自計算）；沒有可用的回答時，CBMC 再以自己的求解器和完整的 `timeout_s` 執行一次。`--cover` 的執行除外：CBMC 不能把它們交給外部求解器。
有多個違反或多個探針時，CBMC 每找到一個就讓 CaDiCaL 從頭求解一次，自己的求解器則接著上一次的結果繼續；它每前進一次就重新獲得一段耐心，用完之前不再輪流。
`details.solver` 記錄每次執行由哪個求解器回答，`details.notes` 說明經過；由 CaDiCaL 回答的執行在 `details.cost` 中沒有 `variables` 與 `clauses`。

verify 執行用掉 2.5 秒 CPU 時間、而且有迴圈在界限處被截斷時，`cbmc` 關卡在它旁邊尋找更小的迴圈界限（執行暫停時進行，記憶體上限為 `memory_mb` 的四分之一）：
`--no-assertions --slice-formula` 的執行只看展開斷言，被截斷的迴圈與遞迴都從 2 開始，不夠的才放大（4 以下每次加 1，8 以下加 2，之後加倍），不超過 `unwind` 或
`unwindset` 的條目。找到之後，verify 以這些界限重新執行；每一次決定判定的執行都必須自己證明所有展開斷言，否則以已批准的界限重跑（有真實的違反時除外）。
界限降低的迴圈不到被截斷迴圈的一半、節省的輪數又不到五分之一時，verify 不重新執行：只有觸及上限之後的執行，或改寫過的程式文本，才使用它們。
某個輸入需要的輪數超過已批准的界限時，不會有成功：該迴圈留在已批准的界限，其他迴圈用較小的界限重新執行。
`details.loop_bounds` 的 `used` 是每次執行使用的界限（空的表示已批准的界限），`search` 是最近一次尋找的結果。是否找到與執行的快慢有關，判定的意義不變。
`unwindset` 中什麼都沒有指到的條目列在 `details.cbmc_warnings` 與診斷 `unwindset`；不存在的函式名稱是 `ERROR`。
兩個檔案各有一個同名的 static 函式 `f` 時，CBMC 把第二個叫作 `f$link1`：條目 `f.0`、`f` 只指第一個，第二個要寫 `f$link1.0`、`f$link1`。
觸及上限的執行之後，尋找最多再用 `timeout_s` 的十分之一，找到時再執行一次。觸及上限的 vacuity 執行以 `--slice-formula` 再執行一次
（`details.argv.sliced`）：只丟棄沒有任何假設或探針用到的指定，假設全部保留；它的路徑缺少輸入，所以不用於原生重放，也不再尋找 CBMC 必須有的執行。

verify、stores、pointers 三種決定判定的執行，每一種可能嘗試多次：任意大小的堆積區塊、每種實際出現的大小各一個區塊，以及各自找到的更小界限（順序在 `leanc/backends/cbmc/verdict_runs.py`）。
每一種的所有嘗試與尋找合計最多用 `4 × timeout_s + 55` 秒的 CPU 時間（CBMC 自己的求解器；CaDiCaL 輪流執行的時間另計，最多同樣多）。
每次執行的記憶體上限是 `memory_mb`，尋找界限時另外最多用四分之一。

CBMC 分析的規模記在 `details.cost`（每次執行的 `program_steps`、`conditions`、`variables`、`clauses`），這些數字與機器快慢無關。
CBMC 的分析執行逾時時，診斷 `cbmc-stopped-run` 寫明停在哪個階段：

| 停在 | 先檢查 |
|---|---|
| `while unwinding loops, last at f.0 iteration N` | 該迴圈是否每次都有進展；診斷 `loop-bounds` 列出的迴圈與 `unwindset` 條目的例子；harness 的輸入範圍 |
| `while building the formula for the solver` | harness 的陣列與物件大小、展開次數 |
| `in the SAT solver` | 寬的乘法、除法與取餘；縮小 harness 的輸入範圍，或把 harness 拆成幾個規格；最後才加大 `timeout_s`；沒有裝 CaDiCaL 時先裝（`leanc doctor`） |
| `while reading the program` | `timeout_s` 是否太小 |

## V2：C++20、Frama-C/WP、Lean 4

```yaml
language: {name: cpp, standard: c++20}     # C++17/20；editable 為 .cpp/.cc/.cxx，標頭建議 .hpp
gates: [compile, static_analysis, sanitizer] # C++ 不能使用 cbmc / wp（沒有可用的 C++ model checker）→ 最佳狀態 UNKNOWN
```

```yaml
gates: [compile, static_analysis, sanitizer, cbmc, wp]
wp:                                        # Frama-C/WP（只支援 C）
  provers: [alt-ergo, z3]                  # Why3 prover 名稱；不可列 qed（WP 內建的化簡器，一定會執行，但不檢查 smoke test）
  prover_timeout_s: 10                     # 每個證明目標的 prover 時限；smoke test 不用此值（見下）。正確的程式碼因逾時而未證明時：加大此值，或在 provers 加入另一個 prover（例如 cvc5）
  timeout_s: 600
  memory_mb: 4096
  require_termination: false               # true：每個迴圈都需要 loop variant，並證明終止
```

ACSL 契約寫在**受保護標頭**中目標函式的原型前（`/*@ requires ... assigns ... ensures ... */`），因此屬於已批准規格。
`-wp-rte`（執行期錯誤守衛）與 smoke test 一律開啟、不能關閉；WP 快取一律停用。每個 smoke test 中，每個 prover 的時限固定為 2 秒
（`-wp-smoke-timeout 2`，即 Frama-C 的預設值），不受 `prover_timeout_s` 與 `--timeout-scale` 影響；smoke test 通過代表
沒有任何 prover 在這 2 秒內證出矛盾（Frama-C 的判定為 timeout、unknown、stepout 或 invalid），所以沒有矛盾的契約在每個
smoke test 上最多讓每個 prover 各用滿 2 秒。這 2 秒是牆鐘時間，忙碌的機器會讓 prover 做得比較少，因此當所有目標都已證明、
關卡即將 PASS 時，每個列出的 prover 會再各跑一次 Frama-C，重做同一組 smoke test，每個 smoke test 有 4 秒 CPU 時間：等待不計入，
也不受 `prover_timeout_s` 與 `--timeout-scale` 影響。這次 prover 證出矛盾 → 與一般 smoke test 失敗相同（`UNKNOWN`）；整次執行沒能及時完成 →
`TIMEOUT`（重跑，或加大 `timeout_s`）；prover 當掉或記憶體不足 → `TOOL_ERROR`（簡化契約，或從 `provers` 移除該 prover；
每個 prover 的記憶體上限是 `memory_mb` 的一半，最多 1000 MB，所以加大 `memory_mb` 只在它小於 2000 時有用）。CPU 時間由執行目錄中的
小型腳本限制，專案因此不能位於 noexec 掛載（`TOOL_ERROR`）。`timeout_s` 是每次執行 Frama-C 的
時限，所以列出 n 個 prover 時，Frama-C 合計最多花 2 + n 倍的 `timeout_s`，每個寫出 `sizeof`、`_Alignof` 或 `offsetof` 的可編輯原始檔再多一次：
證明一次、每個 prover 重做一次，PASS 之後再有一次列出未經證明就採用的性質；多出的一次在重做之前核對大小常數（後兩者不執行 prover）。
PASS 之前，若規格有 `tests` 案例，而且有沙箱（或 `--allow-unsandboxed`），再以 Frama-C 的 `e-acsl-gcc` 建置測試驅動程式與
可編輯程式碼並執行各案例（合計最多 60 秒，隨 `--timeout-scale` 縮放），逐次計算目標函式的 `requires`：assumptions 列出哪些案例在所有子句皆為真時呼叫目標，否則寫明
`precondition NOT witnessed` 與原因。這只是證據，不改變判決；「未見證」也不表示契約矛盾。但若某個案例的呼叫滿足所有 `requires`，卻使已證明的子句為假，
或以 sanitizer 報告結束，證明與程式不一致，判決是 `UNKNOWN`。
接著（同樣需要沙箱，最多 120 秒，通常數秒）Lean C 依參數型別產生最多 1,000 組輸入呼叫目標函式：每次呼叫在各自的行程中執行，先以 E-ACSL 計算所有函式的標註，
再以 AddressSanitizer 與 UndefinedBehaviorSanitizer 執行其中滿足所有 `requires` 的呼叫。標註為假或 sanitizer 報告 → `UNKNOWN`，訊息指出輸入與子句
（`details.contract_replay`）。不算不一致的有：時限用盡、堆疊溢位、E-ACSL 不支援或已知會讀錯的子句。沒有可用輸入時判決不變，assumptions 寫明原因。
可編輯的 C 原始碼只能包含：
`loop invariant` / `loop assigns` / `loop variant` / `assert` / `check`、static helper 的契約（緊接在其定義之前）、
有本體的非遞迴 `predicate`/`logic`、`lemma`。禁止：目標函式上的任何契約（Frama-C 會與批准的契約**合併**）、
`requires \false`、`admit`、`axiom`/`axiomatic`、`inductive`、`ghost`、在註解中使用本檔定義的巨集、註解中的前處理指令
（`#define` 等，Frama-C 會對註解文字再做一次前處理）、`_Pragma` 或 Frama-C 的註解界線標記（`__ANNOT...`）、`#define` 批准標頭 ACSL 中用到的識別字或
`integer`/`real`/`boolean`。

```yaml
gates: [compile, static_analysis, sanitizer, cbmc, lean]
lean:                                      # Lean 4（可選；需要 lean 與 leanchecker）
  spec_file: lean/Spec.lean                # 受保護：模型 + 定理敘述（每個 `def <name> : Prop := ...`）
  proofs: [lean/Proofs.lean]               # 可編輯：AI 撰寫的證明
  theorems:
    - {name: in_bounds, statement: Spec.clamp_in_bounds, proof: Proofs.clamp_in_bounds_proof}
  vectors:                                 # 可選：模型 ↔ C 的差分測試
    generator: lean/Vectors.lean           # 受保護：以模型計算輸入/期望輸出（`lean --run`）
    driver: tests/vectors_driver.c         # 受保護：從 stdin 讀取向量並檢查 C 實作（之後在專案自己的建置中再執行一次）
  timeout_s: 300
```

Lean 關卡在沙箱中以 kernel 檢查證明（可信 checker 是只 import Lean 工具鏈模組（`Lean.CoreM`、`Lean.Replay`、`Lean.Util.CollectAxioms`）的獨立程式，以 `lean --run` 執行，用 `importModules`
把編譯後的規格與證明模組當資料載入，不執行其中任何程式碼，證明檔無法改變 checker 的名稱解析；規格與證明模組的所有宣告先在只含工具鏈模組的環境中由 kernel 重新檢查，證明再對照批准的敘述），以 `leanchecker` 重新 replay，且只接受
`propext`、`Classical.choice`、`Quot.sound` 三個公理；`sorry`、`native_decide`、自訂 axiom 都會使定理「未證明」。關卡即將 PASS 時，toolchain 附帶的 `leanexport` 匯出每個證明
與其依賴的所有宣告，再由第二個 kernel `con-ron`（與 Lean 的 kernel 沒有共用程式碼）從頭檢查，包括「證明的型別就是批准的敘述」：
它拒絕 → `ERROR`（兩個 kernel 不一致）；工具不存在、逾時或它沒有給出判斷 → 仍然 PASS，assumptions 寫明「NOT re-checked」與原因。
判決確定為 PASS 之後，關卡再以 Lean 的 `grind` 尋找前提互相矛盾的定理（這種定理的證明沒有說明任何事）：找到的列在摘要與 assumptions 中，
每個定理的結果在 `details.theorems[i].hypotheses`（`contradictory`、`no contradiction found`、`not examined: <原因>`）。判決不會因此改變，找不到也不表示前提可以成立。
向量 driver 必須在成功時印出恰好一行 `LEANC-VECTORS-CHECKED <n>`，不符時印 `LEANC-VECTOR-MISMATCH k=v ...`。
Lean 結果是關於**模型**的，不會把 C 的判決提升為 `PROVED`。

## Inductive profile（opt-in，只支援 C）

完整範例：[`examples/inductive_sponge`](../examples/inductive_sponge/README.md)。

```yaml
inductive:                                  # 可選；沒有這個區段時，規格的正規形式與雜湊不變
  harness: harness/sponge_inductive.c       # 受保護：含 main() 的 inductive harness
  contracts: inductive/loops.json           # 可編輯：迴圈契約檔（.json）；檔案不存在 = 沒有契約
  functions: [sponge_absorb]                # claimed 函式：不重複的 C 識別字，必須包含 target.function
gates: [compile, static_analysis, sanitizer, cbmc, inductive]
```

* 沒有設定的 `inductive` 區段不會出現在規格的正規形式中（`specs/loader.py` 的
  `SECTIONS_ABSENT_FROM_CANONICAL_FORM_WHEN_UNSET`），所以沒有這個區段的規格，雜湊、批准與判定都不變；加入區段會改變雜湊，
  需要重新批准。
* `harness` 是受保護檔（批准時雜湊鎖定，生成與修復不能寫）。`contracts` 必須以 `.json` 結尾、不能在 `.leanc/` 內；它是可編輯檔
  （修復可以寫，`generate` 不寫，不計入批准的雜湊），規格檔本身不能同時是契約檔（批准會拒絕）。`functions` 至少一項、不可重複，
  必須包含 `target.function`；每個 claimed 函式在可編輯原始碼中恰好有一個非 static 的定義，並且被 harness 直接呼叫。
* 關卡 `inductive` 需要 `inductive` 區段與 `cbmc` 關卡（`VERIFIED_INDUCTIVE` 需要 `cbmc` PASS）。
  `verification.malloc_may_fail: true` 會被規格驗證器拒絕（本版本不支援：malloc 失敗旗標只在 DFCC 步驟有作用，交給之後的 cbmc 會被忽略），
  關卡本身遇到它也回報 `ERROR`。
* 關卡也使用 `verification` 區段的 `unwind`（harness 與函式庫迴圈的展開界限，至少為最長的 assigns 清單 + 2）、`object_bits`
  （同時交給 goto-cc 與 cbmc）、`timeout_s` 與 `memory_mb`（每一次工具執行的上限；`timeout_s` 的計法與 `cbmc` 關卡相同，逾時為 `TIMEOUT`）。
* 需要 `cbmc`、`goto-cc`、`goto-instrument`（`LEANC_CBMC`、`LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT`），三者都必須是經過測試的
  CBMC 5.95.1（`toolchain/cprover.py` 的 `TESTED_INDUCTIVE_CBMC`），否則關卡為 `ERROR`。

### 契約檔（`inductive.contracts`）

```json
{"loops": [
  {"file": "src/sponge.c", "line": 35,
   "invariant": ["i <= len", "s->fill < 144"],
   "assigns": ["i", "__CPROVER_object_whole(s)"],
   "decreases": "len - i"}
]}
```

* 嚴格 JSON：重複鍵、多餘鍵、缺少鍵與錯誤型別一律拒絕（規則 `LOOP_CONTRACT`，關卡回報 `contract_rejected`）。五個鍵都必填：
  `file` 必須是 `sources.editable` 中的檔案；`line`（1 到 10,000,000 的整數）是 `for` / `while` 關鍵字所在的原始行；
  `invariant` 與 `assigns` 各 1 到 16 項；`decreases` 必填（沒有 decreases 時，不終止的迴圈也會通過）。`(file, line)` 不可重複，
  最多 64 個迴圈，整個檔案最多 1,048,576 個字元。
* 契約的位置：在該檔案的 `cbmc --preprocess` 輸出中，linemarker 來源為該行的 `for` / `while` / `do` / `goto` 關鍵字必須恰好一個；
  它必須是 `for` 或 `while`、寫在該原始行上（不是巨集展開出來的迴圈）、`( )` 標頭在同一檔案中結束、本體是 `{` 區塊
  （不是 `;`，也不是 `<%`）。其他情況都是 `contract_rejected`，從不猜測。
* claimed 呼叫會到達的每個迴圈（harness 與 CBMC 函式庫之外）都需要契約：DFCC 之後仍沒有契約的迴圈是 `loop_without_contract`，
  CBMC 不會執行。harness 自己的迴圈不需要契約，但帶契約的迴圈會呼叫的 harness 函式不可以有迴圈（同樣是 `loop_without_contract`）。`do { ... } while (0)`，包括巨集裡的，只有含 `break` 或 `continue` 時才算迴圈，可編輯程式碼中也一樣。harness 走不到的迴圈的契約是 `contract_rejected`（請移除它）。
* 契約只是提案：CBMC 證明 invariant 在進入時成立、從任意滿足 invariant 的狀態走一步後仍成立、迴圈只寫入 assigns 列出的物件
  （包括被呼叫函式的寫入）、decreases 每步嚴格遞減；沒有任何子句被假設。
* 迴圈透過指標寫入時，不要移動該指標，也不要把它（或以 `__CPROVER_object_whole` 涵蓋它的物件）列入 assigns：請移動索引（`p[i]`）。
  迴圈移動指標來讀取時，每次迭代請在指標移動或記憶體改變之前完成所有讀取（例如 `p[0]`、`p[1]`）。
  迴圈呼叫的函式不要使用靜態區域變數：請在檔案作用域宣告，並列入 assigns。違反時關卡是 `INCONCLUSIVE`（`gate_inconclusive`）。
* 巢狀迴圈：外層的 assigns 必須涵蓋內層契約的每一項，外層迴圈所呼叫函式中的迴圈也一樣，即使內層迴圈這次在第一輪就結束。
* assigns 中不能列出位元欄位（`contract_rejected`）：CBMC 以整個位元組遺忘與比較。請列出 struct（`*c`），並在 invariant 中寫出其他成員保持什麼。寫入可能跨到下一個位元組的位元欄位（例如從第 4 位元開始的 8 位元）時，assigns 必須涵蓋整個 struct。
* 帶契約的迴圈（以及它呼叫的函式）不能 `malloc` 或 `free`：請在迴圈之前配置一塊記憶體，在迴圈之後釋放。
* `_Bool` 在迴圈之後可以是 0 到 255 的任何值：需要真假值時，在 invariant 中加上 `found == 0 || found == 1`。
* 內層迴圈本體中宣告、並在離開該迴圈的途中改變的變數，請在該迴圈之前宣告並列入 assigns。從迴圈中呼叫自己的函式，請讓 harness 選擇深度。
* 函式中的 `static const` 表格不受影響（型別只在該函式中定義時，請在檔案作用域宣告它）。兩個檔案可以有同名的 static 函式與物件，以及同名但意義不同的 struct、union、enum 與 typedef。例外（訊息會寫明要改哪個名稱）：讀取 `__func__` 的函式、也出現在 `typeof` 中的名稱、同時是成員或變數名稱的 typedef。
* 呼叫的引數比函式宣告的參數多（`...`）時，若該函式寫入或呼叫任何東西，關卡是 `INCONCLUSIVE`。
* inductive harness 的 `main` 不能有參數：請寫 `int main(void)`。

### 子句文法

每個子句以白名單文法解析（`leanc/lang/c_expr_lexer.py`、`leanc/lang/c_expr.py`），只有完全加括號的呈現結果被插入
`build/` 下的 `cbmc --preprocess` 輸出；原始文字從不交給工具。

* 允許：識別字（區域變數、參數、全域變數、成員名稱）；整數常數（十進位、十六進位、八進位，可加 `u` / `l` / `ll` 後綴；
  有號十進位最大 2^63 − 1，其他最大 2^64 − 1）；二元運算子 `||`、`&&`、`|`、`^`、`&`、`==`、`!=`、`<`、`<=`、`>`、`>=`、`<<`、
  `>>`、`+`、`-`、`*`、`/`、`%`；一元 `-`、`!`、`~`、`*`；成員 `.` / `->`、索引 `[ ]`、括號；轉型到整數型別（`int`、
  `unsigned long`、`size_t`、`uint32_t`…）。
* `invariant` 中可用 `__CPROVER_loop_entry(<lvalue>)`（不可巢狀）。`assigns` 的每一項是 lvalue（名稱、成員、索引、`*p`），
  或 `__CPROVER_object_whole(<指標>)`、`__CPROVER_object_upto(<指標>, <位元組數>)`（逗號只能出現在這裡）。這三個內建名稱不能
  出現在其他位置。CBMC 無法讓範圍的每個位元組都變為任意值時，該契約是 `contract_rejected`：請直接寫該陣列（`m[row]`、`s->buf`）。
* 拒絕：函式呼叫、指定與複合指定、`++` / `--`、`?:`、逗號運算子、取址 `&`、一元 `+`、`sizeof` 與其他 C 關鍵字、量詞
  （`__CPROVER_forall`、`__CPROVER_exists`）、大括號（statement expression、compound literal、區塊）、註解、digraph、浮點常數、
  字串與字元常值、轉型以外的型別名稱與非整數轉型、保留識別字（`__*`、`_[A-Z]*`）、以 `nondet_`、`LEANC_`、`leanc_`、`lean_c_` 開頭的名稱、
  巨集名稱：`sources.editable` 中 `#define` 的名稱，以及 `NULL`、`true`、`false`、`bool`、`EOF`、`errno`、`CHAR_BIT`、`offsetof`
  與 `INT_MAX`、`SIZE_MAX`、`UINT32_MAX` 等界限巨集。子句不做巨集展開，請直接寫數值（例如 `144` 而不是 `SPONGE_RATE`）；受保護
  標頭中的巨集名稱在插入的位置不會展開，goto-cc 編譯失敗，結果同樣是 `contract_rejected`。只允許可列印 ASCII 與空白。
* 上限：每個子句 500 個字元、256 個記號、巢狀深度 32。

## CBMC 檢查類別

| 名稱 | CBMC 旗標 | 強制 |
|---|---|---|
| `bounds` | `--bounds-check` | ✔ |
| `pointer` | `--pointer-check` | ✔ |
| `div-by-zero` | `--div-by-zero-check` | ✔ |
| `signed-overflow` | `--signed-overflow-check` | ✔ |
| `pointer-overflow` | `--pointer-overflow-check` | ✔ |
| `undefined-shift` | `--undefined-shift-check` | ✔ |
| `unsigned-overflow` | `--unsigned-overflow-check` | |
| `conversion` | `--conversion-check` | |
| `float-overflow` | `--float-overflow-check` | |
| `nan` | `--nan-check` | |
| `memory-leak` | `--memory-leak-check` | |
| `pointer-primitive` | `--pointer-primitive-check` | |
| `enum-range` | `--enum-range-check` | |

強制檢查（`MANDATORY_CHECKS`）無法被規格關閉；實際啟用的檢查 = 強制檢查 + `verification.checks` + `contract.safety[].checks`。
CBMC 5.95.1 的檢查漏掉一部分錯誤（`tests/test_cbmc_check_agreement.py` 對每個運算子與算術型別逐一與 clang 的 sanitizer 比對）。Lean C 在 CBMC
讀取的文字中加入檢查或明確的轉換，補上這些：

| 類別 | CBMC 漏掉、由 Lean C 補上的 | 拒絕（`operand-types`，`TOOL_ERROR`） |
|---|---|---|
| `bounds` | 離開成員陣列或二維陣列一列、但仍在同一物件內的索引（`s.a[-1]`、`grid[r][-1]`、`p->a[4]`）；由 0 往下迴繞的 `size_t` 索引（`n` 為 0 時的 `own[n - 1]`）；`&t[i]`（`i` 可等於長度；`*&t[i]` 與 `(&t[i])->m` 不可）；函式庫函式讀寫超出其引數所來自的成員陣列或一列（`strcpy(p->nick, name)`、`memcpy(p->key, s, n)`、`strlen(p->code)`，也經由 `?:`、區域指標、參數、函式傳回值、存在記憶體中的指標與函式指標）；經由這樣的指標讀寫的元素（`at[i]`、`*at++`、`item->price`）在該陣列之外（指向一列的指標以整個表格為準）；`snprintf(r->name, ...)`、`printf("%s", r->name)`、`atoi(r->digits)` 所寫的成員陣列或一列容不下文字，或文字在其中沒有結尾；函式庫呼叫一定會用到的一列 `t[i]`（`i` 必須小於列數），作為文字傳入的 `&r->name + k`（`k` 必須為 0） | 靜態初始值中落在陣列外、或不是數字而讀不出的成員陣列索引 |
| `bounds` | 檔案或其他檔案後來才給出長度的陣列（`extern int t[];`）越過末端；harness 中可變長度陣列的長度不是正數 | 沒有受檢查的檔案給出長度的陣列的元素；在兩個檔案中有不同長度的陣列；大小可變的列、型別名稱與指標；這種陣列的 `sizeof`；與有初始值的變數寫在同一個宣告中、而宣告無法拆開的這種陣列（`for` 的標頭，或名稱之前的屬性、`typeof`、型別定義）；含有浮點數商的長度（這一格都是 `UNKNOWN`，不執行 CBMC） |
| `pointer` | | 由其他型別的指標得到的函式指標（`(int (*)(int))narrow`；CBMC 接受型別相近的函式）；轉換為以 `typeof` 寫出的指標型別 |
| `div-by-zero` | 浮點數除以 `-0.0` | |
| 所有強制類別 | CBMC 不計算的運算式：只有 `default` 的 `switch`、`return (void)t[i];`、`__builtin_prefetch` 的位址、`__builtin_expect` 的第二個引數 | |
| 不屬於任何類別，每個規格都檢查 | 位元組既非 0 也非 1 的 `_Bool`：union 的成員，以及在轉換 `_Bool *` 的原始檔中的變數、陣列元素與 `*p`（`*(_Bool *)&byte`、`memcpy(&flag, &byte, 1)`）；宣告為 `inline` 而不帶 `static` 的函式，只要任一原始檔或 harness 轉換 `_Bool *` 就檢查；若其他型別的位元組可能進入 `_Bool`（`memcpy(&message, wire, sizeof message)`），則檢查程式中的每個 `_Bool`，包括結構成員。CBMC 把這樣的值當作真，編譯後的程式只看最低位元 | |
| 不屬於任何類別，每個規格都檢查 | 寫入字串常值或具有靜態儲存期的 `const` 物件，不論經由哪個指標（`char *`、去掉 `const` 的型別轉換、`strchr` 或 `strtol` 給出的指標）或函式庫函式（`strcpy`、`memcpy`）。CBMC 丟棄前一種寫入、執行後一種，編譯後的程式則當掉 | |
| 不屬於任何類別，每個規格都檢查 | `va_arg` 讀取的型別不是呼叫者傳入的型別（`char`、`short`、`_Bool` 以 `int` 傳入，`float` 以 `double` 傳入），或讀到最後一個引數之後；CBMC 只檢查該型別不大於引數 | 參數清單之後的引數，其 struct 同時含有浮點數與其他成員或沒有名稱；當作普通指標使用的 `va_list`；同名而參數清單不同的兩個函式型別（都是 `UNKNOWN`，不執行 CBMC） |
| 不屬於任何類別，每個規格都檢查 | 交給可能讀取它的函式之後再次使用的 `va_list`，或函式持有期間以另一個名稱改變的 `va_list`：不成立時是 `UNKNOWN`（`cbmc-limit`），不是反例；請交出 `va_copy()` 的副本 | |
| 不屬於任何類別，每個規格都檢查 | 標頭檔或 harness 中的組合語言敘述不會被執行到（CBMC 略去它的作用）；不成立時是 `UNKNOWN`（`cbmc-limit`），不是反例。文字為空的屏障、`pause`、`nop` 與記憶體柵欄不加檢查 | |
| 不屬於任何類別，每個規格都檢查 | 有傳回值的函式不會執行到右大括號而沒有 `return`（`main()` 除外），也不會執行到沒有值的 `return;`；不成立時是 `UNKNOWN`（`missing-return`），不是反例 | |
| `unsigned-overflow` | 無號數的 `-x`（CBMC 的檢查方向相反：`x` 不為 0 時通過）；`-1u` 也是迴繞 | `offsetof(struct s, m[i - 1])` 這類非常數索引；位元欄位的宣告型別比計算型別寬時的 `+=`、`-=`、`*=` |
| `conversion` | 放不進位元欄位的值、由位元欄位讀入較小型別的值、轉換為列舉型別的值；沒有同時要求 `unsigned-overflow` 時 `unsigned char` 與 `unsigned short` 的 `++`、`--` | 位元欄位的 `++`、`--` 與結果可能放不下的複合指定（請寫 `s.n = s.n + 1`）；`__builtin_choose_expr` 或 `_Generic` 中的位元欄位 |
| `nan` | 0 乘以無限大（0 在左邊） | 浮點數的 `x *= y`（`y` 是有限的常數或整數時除外） |
| `float-overflow` | `double` 轉換為 `float` 時變成無限大 | `f += d`（`float` 與 `double`） |
| `enum-range` | 經指標讀取的列舉成員（`p->mode == ON`） | 經指標讀取、列舉型別沒有名稱的成員 |

不在任何類別中：靜態初始值等常數運算式中的迴繞與截斷、無號數 `<<` 移出的位元（與 clang 的 `unsigned-integer-overflow` 相同）、數學函式的結果
（`nan`、`float-overflow` 只看運算子與轉換；`nan` 也會回報 `x / INFINITY`，儘管結果是 0）、由空指標算出而沒有存取的位址（`&p->m`）。窄的無號型別的 `++`、`--` 超出範圍時，CBMC 以
`unsigned-overflow` 回報，雖然 C 先提升為 `int` 再轉換；窄的有號型別只由 `conversion` 回報。`wp` 關卡以 Frama-C 的執行期守衛檢查 `unsigned-overflow` 與
`conversion`；它不產生目標的寫法（無號數的 `-x`、負值轉換為較寬的無號型別、轉換為可能放不下該值的列舉型別、由列舉型別轉換為放不下其所有值的型別，複合指定中的轉換也算）在要求該類別時不會是 `PROVED`，並指明檔案與行；
浮點值轉換為列舉型別，以及 Frama-C 丟棄的運算式（值未被使用：`(void)(7 / a);`、`n = (7 / a, 1);`、`*p++;`），不論要求哪些類別都不會是 `PROVED`；
`memory-leak`、`pointer-primitive`、`enum-range` 不由 `wp` 檢查，會寫在它的假設中。
可編輯單元與 harness 中每個由浮點值到整數型別的轉換都檢查範圍（NaN 或放不進該型別的值是反例），不需要 `conversion`；`conversion` 本身不回報 NaN。
在靜態初始值、列舉常數等常數中，這種轉換只能用數字、列舉常數與 `+ - * /`（`sizeof` 等為 `TOOL_ERROR`），而且值必須放得進該型別。
`inductive` 關卡只使用強制檢查（從任意狀態出發，合法的模運算環繞與洩漏沒有意義）；其他類別只有 `cbmc` 關卡的有界結果。
`--unwinding-assertions` 在 verify 與 vacuity 執行中永遠開啟（通過時的 `--cover location` 執行不帶，該執行不影響判決），後面緊接 `--no-self-loops-to-assumptions`：跳回自己的迴圈（`for (;;) {}`、`while (1);`）不會被 CBMC 變成假設，在允許的輸入上永不結束時展開斷言失敗（`INCONCLUSIVE`）。程式讓指標指向函式內層區塊的變數或複合字面值時（或測試框架以 `__CPROVER_havoc_object` 等函式改變物件時），verify 執行另帶 `--retain-trivial-checks`：在區塊內檢查過的存取，於區塊結束之後重複時再檢查一次。
規格中沒有「任意額外 CBMC 參數」欄位，避免以旗標削弱驗證。

## Harness 撰寫規範

```c
#include "leanc.h"          /* LEANC_ASSUME, LEANC_REACH, nondet_* 宣告 */
#include "safe_array.h"

int main(void) {
    size_t len = nondet_size_t();
    LEANC_ASSUME(len <= 8);                 /* 前置條件：不要過度限制！ */
    ...
    int rc = safe_array_get(arr, len, idx, out);
    LEANC_REACH("after_call");              /* vacuity 探針：必須可達 */
    if (...) { LEANC_REACH("in_range"); assert(rc == 0 && *out == arr[idx]); }
    return 0;
}
```

* 每個分支至少一個 `LEANC_REACH`，呼叫之後至少一個。任何探針不可達 → `UNKNOWN`（vacuous）。
* 沒有任何執行到達的斷言不檢查任何事，而關卡仍會通過；通過時報告列出 harness 檔中從未到達的行（見 status-semantics.md）。必須到達的分支請在斷言之前放一個探針：
  `if (rc != OK) { LEANC_REACH("error"); assert(out == NULL); }`；蘊含式 `assert(!p || q)` 也請這樣改寫，否則 `p` 從不成立時不會被發現。
* 至少要有一次執行進入 `target.function`（直接呼叫，或經由另一個可編輯函式），否則 `cbmc` 關卡為 `UNKNOWN`：對它什麼都沒有驗證。
* 以 `assert` 回報錯誤結果。`abort()`、`exit()` 或 `_Exit()` 的非 0 狀態，以及 `main()` 傳回的非 0 值也算不成立的主張（反例），在受保護標頭檔的 helper 或巨集中也一樣。
  `exit(0)` 與 `return 0` 只是排除這個輸入（`malloc_may_fail: true` 時也用於配置失敗之後）。列印不是主張：只會列印的 harness 只檢查它所執行的程式碼的記憶體與算術，
  錯誤的結果不會被回報，報告的假設中會寫明（連這類檢查都沒有時是 `UNKNOWN`）。
* 專案檔案的 `#define NDEBUG` 不可關掉 harness 或測試驅動程式的 `assert` 或其他檢查，也不可關掉它們會執行到的受保護標頭檔函式中的檢查，否則是 `UNKNOWN`
  （少的是直接寫在 harness 的 `main()` 裡的 `assert()` 時是 `TOOL_ERROR`）；請移除它，或在它之後、`#include <assert.h>` 之前寫 `#undef NDEBUG`。
* `main(int argc, char **argv)` 可以使用；它讀取這兩個參數時不做原生重放（`(void)argc;` 不算讀取）。
* 要證明某個界限真的被探索到，在該界限上放一個探針：`if (len == MAX_LEN) LEANC_REACH("len_max");`。harness 的假設比 `MAX_LEN` 更嚴時，
  這個探針不可達，結果是 `UNKNOWN`。`verification.input_bounds` 做不到這一點：它只是文字。
* 每個 `nondet_*` 都要有宣告：`leanc.h` 宣告了 `nondet_int`、`nondet_uint`、`nondet_long`、`nondet_ulong`、`nondet_llong`、`nondet_size_t`、`nondet_char`、`nondet_uchar`、`nondet_short`、`nondet_bool`、`nondet_int32_t`、`nondet_uint32_t`、`nondet_int64_t`、`nondet_uint64_t`，其他的在 harness 中以明確的回傳型別宣告（如 `unsigned long long nondet_ulonglong(void);`）。CBMC 把未宣告的函式當成回傳 `int`，輸入只涵蓋 `int` 的值；CBMC 的 `function 'f' is not declared` 警告會使 `cbmc` 關卡不會 PASS（無違規時為 `INCONCLUSIVE`（`UNKNOWN`）；違規仍是反例）。沒有型別說明符的宣告（如 `extern nondet_wide();`，或沒有型別的 K&R 參數）會被 CBMC 默默當成 `int`；`cbmc` 關卡以 gcc `-Wimplicit-int -Wmissing-parameter-type` 檢查每個前處理後的單元，任何帶這兩個標記的診斷都列為 `implicit-int`，關卡不會 PASS（無違規時為 `INCONCLUSIVE`（`UNKNOWN`）；違規仍是反例）。gcc 遇到語法錯誤會略過其後的內容，因此 gcc 回報的任何帶原始碼位置的 `error:`（例如 CBMC 專用語法 `__CPROVER_bool`、契約、迴圈不變式，或 `-std=gnu89` 下的 C99 `for` 宣告）也會使關卡不會 PASS（無違規時為 `INCONCLUSIVE`；違規仍是反例），列於 `details.implicit_int_check.gcc_errors`。這三處的「違規仍是反例」仍受無函式本體規則限制：函式沒有函式本體、且不是 `nondet_*`、`__CPROVER*`、`__builtin_prefetch`、`__builtin_expect` 時，路徑中對名為 `return_value_<f>` 的變數（CBMC 存放呼叫回傳值的暫存變數，程式中同名的變數也算）有賦值的違規，以及 CBMC 自己針對它回報的 `<caller>.no-body.<f>` 屬性違規，都是 `unmodelled-callee` 診斷，不是反例，不論失敗的檢查是否依賴該值（未宣告或沒有型別說明符的函式若沒有函式本體也一樣；CBMC 何時寫入該暫存變數，見[「無函式本體的函式（CBMC）」](gate-cbmc.zh-Hant.md#無函式本體的函式cbmc)）。明確寫成 `int nondet_x(void);` 仍只涵蓋 `int` 的值（harness 即規格，屬設計行為）。
* 條件用 `==` 比較：`assert(rc = E)`、`LEANC_ASSUME(n = 8)`、`if (rc = E)` 這類直接把指定當作真值的寫法使 `cbmc` 關卡不會 PASS（`UNKNOWN`，`harness_condition_assigns`；
  在 inductive harness 中是 `ERROR`）。gcc 對轉換為 `_Bool` 的指定給出同一個警告，所以 `flag = n = 0`、`return g = v;` 這類陳述式也會被拒絕。要保留指定，就讓它自成一個陳述式，
  或明確比較其值：`LEANC_ASSUME((x = nondet_int()) > 0)`、`assert((p = next(it)) != NULL)`、`flag = (n = 0) != 0`。不可編輯的標頭檔中的程式碼也適用。
  不偵測：自帶括號的 `assert((rc = E))`、給引數加括號或取反的檢查巨集（`assert((c) && "msg")`、`if (!(c))`）、指定外面的型別轉換或逗號運算子、`assert(rc |= 1)`、
  位於條件更內層的指定、`++` 與 `--`、參數不是 `_Bool` 的 helper 函式（`void check(int ok)`）、會寫入的 helper 函式、
  `__builtin_choose_expr` 之內對列舉物件或位元欄位的指定、`assert`、`if`、`while` 或 `for` 中對 `_Atomic` 物件的指定、
  名稱帶括號的內建函式（`(__VERIFIER_assume)(n = 4)`；此時報告會寫明假設未列出）。
* 後置條件要「強」：檢查實際值（`*out == arr[idx]`），不只是回傳碼範圍，避免「固定回傳值」式修復。實作通過之後，`leanc spec strength <spec>` 會列出測試與 harness 仍放行的小改動（見 trust-model.md）。
* `LEANC_ASSUME` 只表達真正的前置條件；過強的 assume 會讓驗證失去意義；通過時報告會列出沒有任何執行到達的函式與行，可協助發現。
* 指標用指定選物件，不要用假設：`view.cell = nondet_bool() ? first : second;`。`struct view v; LEANC_ASSUME(v.cell == first || v.cell == second);` 不告訴 CBMC 是哪個物件，
  經由它的寫入會消失，所以關卡為 `INCONCLUSIVE`（`details.unknown_pointers`）；直接的 `LEANC_ASSUME(v.cell == first)` 可以，寫在 helper 函式裡則不行。
  以分支選定（`if (v.cell != first) return 0;`），或同一個 helper 也用在斷言裡時，任意的指標還可能是另一個物件的結尾，正確的程式碼也會得到 `COUNTEREXAMPLE_FOUND`。
* 記憶體區塊用 `malloc` 或 `calloc` 配置，不要直接呼叫 `__CPROVER_allocate`：CBMC 可能給它與要求不同的大小，所以 `cbmc` 與 `inductive` 關卡拒絕它（`TOOL_ERROR`）。
* 在有 `inductive` 關卡的規格中不要使用原子內建函式（`__atomic_*`、`__sync_*`；`__atomic_test_and_set` 除外），harness 中也一樣；記憶體柵欄與 `__atomic_clear` 只能放在歸納 harness 不會執行到的函式裡：否則該關卡是 `INCONCLUSIVE`，並指出每一處；改寫成一般的存取（`count = count + 1;`），或不使用該關卡。
* 會改變狀態的呼叫寫成獨立的敘述，再斷言結果：`int rc = pop(&q, &v);`，然後 `assert(rc == 0 && v == expected);`。用在不同變數上的兩個呼叫（`assert(push(&s, v) == model_push(&m, v))`）可以留在同一個斷言裡；`assert(q.count == pop(&q, &v))` 這類結果取決於 C 未規定的求值順序的運算式，會使 `cbmc` 與 `inductive` 關卡為 `INCONCLUSIVE`（見[「求值順序（CBMC）」](gate-cbmc-c-code.zh-Hant.md#求值順序cbmc)）。
* harness 只能由人撰寫/審查；可編輯原始碼中禁止出現 `__CPROVER_*` / `LEANC_*`。
* harness 與受保護標頭檔必須讓 clang 與 CBMC 讀到相同的程式：依 `__clang__`、`__GNUC__`、`__STDC_VERSION__`、`__OPTIMIZE__`、`__CPROVER__` 等巨集或 `__has_include` 選擇不同的程式碼、三字元序列、把 `__LINE__` 當作值使用且寫成跨多行的巨集呼叫、以及 harness 中的 `#line`，都會使 `cbmc` 關卡為 `INCONCLUSIVE`（`UNKNOWN`，`project_text_differs`），`inductive` 關卡為 `ERROR`；只改變標註或診斷 pragma 的檢測通常可以通過（見[「程式文字（CBMC）」](gate-cbmc.zh-Hant.md#程式文字cbmc)）。含 `wp` 關卡的規格中，受保護標頭檔也必須讓 clang 與 Frama-C 讀到相同的程式（Frama-C 不定義 `__GNUC__` 與 `__clang__`），否則 `wp` 為 `TOOL_ERROR`，只改變標註的檢測也不例外；`compile.defines` 或專案檔案若提供系統標頭檔或函式庫巨集會讀取的名稱（例如 `__WCHAR_TYPE__`、`SCHAR_MAX`、`_FORTIFY_SOURCE`），`wp` 同樣為 `TOOL_ERROR`（同表「程式文字與大小常數（WP）」列）。

### inductive harness（`inductive.harness`）

```c
int main(void)
{
    struct sponge *s = malloc(sizeof(struct sponge));
    LEANC_ASSUME(s != NULL);
    LEANC_ASSUME(s->fill < SPONGE_RATE);          /* 狀態不變量，其餘欄位任意 */
    size_t len = nondet_size_t();
    LEANC_ASSUME(len <= ((size_t)1 << 48));
    uint8_t *data = malloc(len);
    LEANC_ASSUME(data != NULL);
    int rc = sponge_absorb(s, data, len);         /* claimed 呼叫：之後不能再有假設 */
    LEANC_REACH("absorb_returned");
    assert(rc == SPONGE_OK);
    assert(s->fill < SPONGE_RATE);
    free(data);
    free(s);
    return 0;
}
```

* `main()` 只定義一次且在 harness 檔中；它以 `LEANC_ASSUME` 在任意狀態上假設狀態不變量，直接呼叫 claimed 函式，在呼叫之後斷言，
  且至少有一個 `LEANC_REACH`（沒有就是 `ERROR`）。harness 本身可以使用巨集與 `nondet_*`；每個 `nondet_*` 都要宣告
  （goto-cc 以 `--verbosity 2` 執行，`function 'f' is not declared` 警告是 `undeclared_function`，`UNKNOWN`）。
* 每條路徑最多一次 claimed 呼叫（harness 中的呼叫）：Lean C 在 harness 副本的每次 claimed 呼叫前插入
  `__CPROVER_assert(leanc_claimed_calls == 0, "leanc_claimed_call:<f>")`，所以任何 claimed 函式都不會從另一次 claimed 呼叫的結束
  狀態開始。要涵蓋多個函式，就用分支讓每條路徑只呼叫其中一個。違反是 `ERROR`。
* claimed 呼叫之後不能有假設（`LEANC_ASSUME` 或 `__VERIFIER_assume`）：同一函式內位於第一次 claimed 呼叫之後的假設在建置時拒絕，
  其他路徑上的假設由插入的 `leanc_assume_after_claimed_call` 斷言逐路徑檢查；假設中也不能呼叫 claimed 函式。違反是 `ERROR`。
* 探針：vacuity 執行除了 harness 的每個 `LEANC_REACH` 位置，還要到達每個 claimed 函式入口的 `leanc_function:<f>`、每個帶契約迴圈
  本體開頭的 `leanc_loop:<file>:<line>`，以及 harness 中每次 claimed 呼叫返回之後的 `leanc_return:<f>`；任何一個沒到達都是
  `vacuous_harness`（`UNKNOWN`）。
* 其他 `ERROR`：claimed 函式以直接呼叫以外的方式使用（取址、函式指標、同名遮蔽）或從未被呼叫；函式本體中參考 `main`；
  進入 claimed 函式之前執行了任何可編輯函式（假設中的可編輯 predicate、setup 呼叫、claimed 呼叫的引數；每個可編輯函式都會被插入
  入口檢查）；`main()` 中除了唯一一個位於最後的頂層 `return`（它的非 0 值是未證明的性質）以外的 `return`，或 `main()` 中的 `goto`；`main()` 中從最後一個
  `LEANC_ASSUME`（沒有就從開頭）到第一次直接 claimed 呼叫結束之間的 `=`、複合指定、`++`、`--`（一般宣告 `T x = ...;` 的 `=` 除外）；
  harness 翻譯單元（包括它引入的標頭）在函式本體中，或在檔案範圍當作值（例如函式指標初始值）使用 `exit`、`abort`、`_Exit`、
  `quick_exit`、`longjmp`、`raise` 等完整性關卡的終止 / 非區域跳躍名稱，以及 `err`、`errx`、`verr`、`verrx`（CBMC 會默默剪掉這些
  路徑）；任何 `leanc_` 或 `lean_c_` 開頭的名稱（不分大小寫）；讀取可編輯原始碼定義、且 inductive 執行保留其初始值的物件（const 或含 const 成分）；
  引入可編輯原始檔；有無 `-DLEANC_VACUITY_CHECK` 的兩份前處理結果除 `LEANC_REACH` 展開外不同；宣告 `__CPROVER_` 名稱。
* harness 翻譯單元（包括它引入的標頭）中不能有 gcc 標記為沒有型別說明符的宣告（如 `extern nondet_len();`、沒有型別的 K&R 參數），也不能有 gcc
  無法剖析的 CBMC 專用語法（`__CPROVER_bool`、量詞、契約）：`inductive` 關卡在插入任何內容之前，以 gcc 對 harness 的兩份前處理文字做與
  `cbmc` 關卡相同的檢查，帶 `[-Wimplicit-int]` / `[-Wmissing-parameter-type]` / `[-Wshift-count-overflow]` / `[-Wshift-count-negative]` 標記的診斷或帶原始碼位置的 gcc `error:` 都是 `ERROR`。CBMC 建置把 `char`
  當成無號時 gcc 會收到 `-funsigned-char`。只寫參數名稱而沒有型別的原型（`long f(x);`）只得到不帶標記的 gcc 警告，不會被報告。
* harness 翻譯單元與每個可編輯單元的前處理文字（包括標頭，不含字面值）不能含有 CBMC 5.95.1 讀作關鍵字或不帶訊息地丟棄、而 gcc 與
  clang 讀作一般名稱的詞：`__CPROVER_` 關鍵字（`__CPROVER_thread_local`、`__CPROVER_bool` 等）、`__declspec`、`_declspec`、
  `__offsetof__`、單獨的 `offsetof`、`__cdecl`、`__cdecl__`、`_cdecl`、`__stdcall`、`_stdcall`、`__fastcall`、`_fastcall`、
  `__thiscall`、`__vectorcall`、`__clrcall`、`__w64`、不是作為屬性名稱的 `__aligned` / `__aligned__`、gnu89/gnu90 規格中的
  `restrict`、建置標準不是 gnu 標準時可編輯單元中的 `asm` 與 `typeof`，以及任何其他沒有被呼叫的 `__CPROVER_` 名稱；違反是 `ERROR`（名為 `__CPROVER_thread_local` 的 `typedef` 會讓輸入在 CBMC
  中變成 `int`，名為 `__w64` 的欄位會從結構中消失）。CBMC 5.95.1 以不同大小、對齊或精度處理的型別字詞同樣是 `ERROR`：`__bf16`、`_Float32x`、
  `_Float64x`、`__float80`、`_Float128x`、`_Decimal32`、`_Decimal64`、`_Decimal128`、`_Complex`、`__complex__`、`__complex`（glibc 在
  `_GNU_SOURCE` 下的 `<stdlib.h>`、`<math.h>` 宣告 `_Float32x`/`_Float64x` 函式，`<immintrin.h>` 使用 `__bf16`，`<complex.h>` 使用
  `_Complex`；這樣的專案得不到 inductive 判定）。harness 文字中的 `long double`、`_Generic`、
  `mode` 屬性、`_Nonnull`、`__pascal`、`_Float16` 等兩個前端讀法不同的字（[「兩個前端讀法不同的字」](gate-integrity.zh-Hant.md#兩個前端讀法不同的字)）同樣是 `ERROR`；有界 harness 中則使
  `cbmc` 關卡為 `INCONCLUSIVE`。
* harness 翻譯單元（複製模型也一樣）與可編輯單元不能定義同一個函式或物件，`static` 定義與同一標頭中的定義也不例外：goto-cc 連結時
  對每個名稱只保留一個定義且不輸出訊息，所以連結前先比對各單元的符號表，違反是 `ERROR`（請為可編輯的那個改名）。受保護標頭中定義、且 harness 與可編輯原始檔都包含的 C99
  `inline` 函式會因此被拒絕，即使可編輯原始檔帶有它的 `extern inline` 宣告。定義位置不指向任何檔案的函式或物件（只有
  `#line 1 "<reference>"` 這樣的行指示才會把定義放在那裡）也是 `ERROR`，除非它是 CBMC 5.95.1 自己定義的 28 個物件之一；位於這種位置、名稱帶 `__CPROVER_` 前綴的參數或區域變數同樣是 `ERROR`。
  前處理文字也在編譯之前檢查：位於名稱為空、或以 `<` 或反斜線開頭的行標記之下的文字，以及任何不是位於前處理器所寫的行標記、`#pragma`
  或 `#ident` 行開頭的 `#`，都是 `ERROR`（在這種位置重新宣告內建函式，例如 `void __CPROVER_havoc_slice(void *, unsigned char);`，
  任何符號檢查都看不到）。`#pragma CPROVER` 行（包括由 `_Pragma` 寫出的）也是 `ERROR`：它會讓 CBMC 對其後的文字關閉自己的檢查，
  即使它位於受保護標頭檔中。
* inductive harness 引入的系統標頭所宣告的名稱是函式庫名稱：可編輯程式碼定義它們時完整性關卡為 `SYMBOL_OVERRIDE`，與驗證 harness 相同。
* 批准審查畫面（`spec review`、互動式 `spec approve`）從不讀取 inductive harness：它永遠顯示為 `NOT READ`，所以它使用了哪些由可編輯
  程式碼定義的名稱，必須由批准者從 harness 文字判斷（有 `inductive` 區段的 C spec，`spec review` 一律 exit 30；C++ spec 不計算列表）。
* verify 執行使用 `--no-self-loops-to-assumptions`：呼叫之後的 `for (;;) {}` 是展開斷言失敗（`INCONCLUSIVE`），不是被剪掉的路徑。
* 列出的 `LEANC_ASSUME` / `__VERIFIER_assume` 逐條寫進範圍，但只是涵蓋狀態的上界：宣告的初始值、最後一個 `LEANC_ASSUME` 之前的
  寫入、第一次 claimed 呼叫之後的寫入、`main()` 沒有直接呼叫 claimed 函式時其中的任何寫入、包住斷言的分支與 helper 函式都會進一步
  縮小涵蓋的狀態，且不會被偵測。結論只和斷言一樣強：請斷言功能性的後置條件，而不只是回傳碼。
* inductive 執行不檢查洩漏（強制檢查類別不含 `memory-leak`）。

## 專案設定 `leanc.yaml`（可選）

```yaml
provider: mock        # 預設 LLM provider：mock | openai
mock_dir: mock
sandbox: auto         # auto | none
```

設定檔不能改變檢查、界限、關卡或批准規則。

## LLM provider 環境變數

| 變數 | 說明 |
|---|---|
| `LEANC_API_KEY`（或 `OPENAI_API_KEY`） | API key（不會寫入日誌/報告；子行程看不到） |
| `LEANC_BASE_URL` | OpenAI 相容端點，預設 `https://api.openai.com/v1` |
| `LEANC_MODEL` | 模型名稱（必填） |
| `LEANC_LLM_TIMEOUT` | 請求逾時秒數 |
| `LEANC_LLM_JSON_MODE=1` | 送出 `response_format: json_object` |
| `LEANC_HOME` | 批准金鑰與帳本目錄（預設 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`） |
| `LEANC_JOBS` | `--jobs`（一個關卡內最多同時執行幾次工具）的預設值 |
| `LEANC_CLANG` / `LEANC_CBMC` | 指定工具路徑 |
| `LEANC_GOTO_CC` / `LEANC_GOTO_INSTRUMENT` | 指定 `inductive` 關卡的 goto-cc 與 goto-instrument 路徑（必須與 cbmc 同為 5.95.1） |
| `LEANC_CLANGXX` / `LEANC_FRAMAC` / `LEANC_LEAN` | 指定 clang++、frama-c（需 ≥ 33，含 WP）、lean 的路徑 |
| `LEANC_CADICAL` | 指定第二個 SAT 求解器 `cadical`（只用 2.1.2 或 1.7.3；設為 `none` 之類找不到的名稱即關閉） |
| `LEANC_LLVM_DWARFDUMP` | 指定 `llvm-dwarfdump`（LLVM 主版本須與 clang 相同；`cbmc` 關卡用它讀取記錄佈局） |
