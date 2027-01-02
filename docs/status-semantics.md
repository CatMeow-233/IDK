# 驗證狀態語意

| 狀態 | exit | 意義 | 何時出現 |
|---|---|---|---|
| `VERIFIED_BOUNDED` | 0 | 在**已批准的 harness、其輸入限制、unwind 界限與所啟用的檢查類別**下，CBMC 找不到違反；所有迴圈已完全展開（unwinding assertions 通過）；所有 `LEANC_REACH` 探針可達（非 vacuous）；其他必要關卡也通過 | 所有必要關卡 PASS，包含 `cbmc`，且不含 `wp` 與 `inductive`（`wp` 也 PASS 時為 `PROVED`，`inductive` 也 PASS 時為 `VERIFIED_INDUCTIVE`） |
| `VERIFIED_INDUCTIVE` | 0 | **只由 opt-in 的 `inductive` 關卡產生**：`VERIFIED_BOUNDED` 的所有條件都成立，而且 CBMC 以 DFCC 迴圈契約（`goto-instrument --dfcc main --apply-loop-contracts`）證明：受保護的 inductive harness 中照原樣撰寫的 `main()` 的每一次執行（每條路徑最多呼叫一次 claimed 函式，即 `inductive.functions` 中的函式），都滿足在該路徑上執行到的 harness 斷言，且只檢查強制檢查類別（`MANDATORY_CHECKS`）；契約檔中每個帶契約的迴圈都以歸納法證明（invariant 在進入時成立並被一步保持、只寫入 assigns 列出的物件、decreases 每步嚴格遞減）；vacuity 執行到達所有探針。非 const 的 static 物件從任意值開始，記憶體配置總是成功。範圍見下方「`VERIFIED_INDUCTIVE` 的範圍」；**永遠不會被提升為 `PROVED`** | 所有必要關卡 PASS，包含 `cbmc` 與 `inductive`，且不含 `wp` |
| `PROVED` | 0 | **只由 V2 的 `wp` 關卡產生**：Frama-C/WP 證明了已批准（寫在受保護標頭中）的 ACSL 契約的所有證明義務與所有執行期錯誤守衛（`-wp-rte`），smoke test 沒有發現矛盾的前置條件或死碼（2 秒時限的一次，加上每個 prover 各有 4 秒 CPU 時間的一次），WP 套用了每一項有語意影響的 `compile.flags` 以及建置的 `char` 有號性，Frama-C 前處理進入的快照檔案與 `clang -E` 依序相同（Frama-C 先搜尋 `sources.include_dirs`；不同或缺少前處理文字時 `wp` 為 `TOOL_ERROR`），所證明的專案文字以及其中的 `sizeof`、`_Alignof`、`offsetof` 與 clang 編譯的相同（不同時為 `TOOL_ERROR`；函式庫巨集的值與函式庫型別的寬度、有無號以 Frama-C 的標頭檔為準，不比較），程式碼沒有 WP 模型的缺口（有則為 `UNKNOWN`），且其他必要關卡全部通過。對所有滿足前置條件的輸入成立（不受 unwind 界限限制），但只相對於該契約、WP 的 Typed+nocast 記憶體模型（指標可能指到的全域變數都在記憶體中；指向不同純量型別的指標視為不重疊，此外不假設契約沒有寫明的指標分離）、x86_64 機器模型、Frama-C libc 規格、受保護標頭中的公理、匯入的 Why3 模組、admit 子句、內嵌組合語言列出的輸出與沒有函式本體的函式的契約（逐條列在 `assumptions`，連同 Frama-C 沒有使證明作廢的警告）與所列 prover；除非規格要求 termination，否則是部分正確性。CBMC（包括 `inductive` 關卡）與 Lean 都不會產生此狀態 | 必要的 `wp` 關卡 PASS 且其他必要關卡 PASS |
| `COMPILE_ERROR` | 10 | 原始碼無法編譯，或無法與可信測試 driver 連結 | compile 關卡失敗；sanitizer 建置失敗；Lean 向量 driver 建置失敗 |
| `STATIC_ANALYSIS_WARNING` | 11 | Clang Static Analyzer 回報問題且政策為 `block`；或強制的原始碼完整性關卡（`leanc-integrity`）發現驗證敵對構造 | static_analysis / integrity 關卡 FAIL |
| `RUNTIME_TEST_FAILED` | 12 | 可信測試在 ASan/UBSan/LSan 下，或在專案自己的建置中失敗（sanitizer 報告或結果與預期不符） | sanitizer 關卡 FAIL；lean 關卡 FAIL（向量 driver 的執行失敗：C 實作與 Lean 模型不符、sanitizer 報告、結束碼非 0 或輸出超過上限） |
| `COUNTEREXAMPLE_FOUND` | 13 | CBMC 找到具體反例（真實的執行路徑，即使 unwind 不足也成立）；或 `wp` 關卡中有 prover 把某個證明義務判為 INVALID（不是 CBMC 軌跡，也不一定是具體的執行路徑：該義務可能依賴可編輯的 loop invariant 或 helper 契約） | cbmc 關卡 FAIL；wp 關卡 FAIL（`inductive` 關卡從不 FAIL，它的失敗都是 kind `unproved`，不是反例） |
| `UNKNOWN` | 20 | 無法下結論：unwind 不足、harness vacuous / 無探針 / vacuity 檢查停用、某個輸入在編譯後的程式中失敗而 CBMC 沒有找到違反（原生重放）、必要關卡被略過（例如沒有沙箱）、沒有形式化關卡（例如 C++ 規格）、WP 目標或 Lean 定理尚未證明、WP 的 smoke test 失敗（矛盾的契約、死碼，包括控制流永遠到不了的敘述）、WP 的所有目標都已證明但有 `compile.flags` 項目或建置目標的 `char` 有號性未被 Frama-C 套用（Frama-C 模型下的判決保留在 `wp` 階段的 `details.frama_c_model_verdict`）、WP 的所有目標都已證明但某個測試案例或 Lean C 產生的呼叫使已證明的子句為假或以 sanitizer 報告結束（證明與編譯後的程式不一致）、WP 的所有目標都已證明但程式碼有 WP 模型的缺口（`details.model_gaps`：Frama-C 印出不在無害名單上的警告，例如 union 成員存取，或指向不同型別的指標之間的轉換；或 WP 會無聲誤讀的位元欄位、求值順序未定的運算式、去掉 `volatile` 的指標轉換、被後面的初始值取代且帶有副作用的初始值、可能移出 struct 成員的指標）、`inductive` 關卡 INCONCLUSIVE（迴圈沒有契約、契約被拒絕、歸納步驟或性質未證明、疑似不終止、探針不可達、函式未宣告） | 任一必要關卡 INCONCLUSIVE / SKIPPED；或成功被撤回（見下方「執行期間工作區被修改」） |
| `TIMEOUT` | 21 | 工具超時（CBMC 求解、測試執行、`inductive` 關卡的任一工具步驟、WP 的 Frama-C 執行…；逾時永遠不是部分通過） | 任一必要關卡 TIMEOUT |
| `TOOL_ERROR` | 30 | 工具缺失、崩潰、輸出無法解析、記憶體耗盡、後端內部錯誤；`wp` 的 smoke test 中 prover 失敗；`inductive` 關卡 ERROR（`cbmc`、`goto-cc`、`goto-instrument` 不是經過測試的 5.95.1、違反 harness 規則或可信符號規則、CBMC 無法判定的性質）；也包括 provider 失敗：已建立的 provider 在生成時出錯或生成的程式碼被拒絕（`generate`、`run`），`run` 無法為生成建立 provider，或需要修復時無法建立 provider（`repair`、`run`；驗證判定保留在 `initial_status` / `verification.status`，原因在 `messages`） | 任一必要關卡 ERROR；或上述 provider / 生成失敗 |
| `SPEC_UNAPPROVED` | 40 | 沒有可信任的規格：未批准、規格/harness/測試/標頭被改、簽章無效。**報告中的任何結果都不是驗證結果** | spec 關卡 |
| `REPAIR_EXHAUSTED` | 50 | 修復達到最大回合數，或批准在修復期間失效而提前停止，仍未得到成功狀態；工作區未修改，最佳候選碼保存在 `best-candidate/` | repair / run |

## 彙總優先順序（最差在前）

```
SPEC_UNAPPROVED > REPAIR_EXHAUSTED > COMPILE_ERROR > COUNTEREXAMPLE_FOUND > RUNTIME_TEST_FAILED
  > STATIC_ANALYSIS_WARNING > TOOL_ERROR > TIMEOUT > UNKNOWN > VERIFIED_BOUNDED > VERIFIED_INDUCTIVE > PROVED
```

未通過的必要關卡照常貢獻自己的狀態（INCONCLUSIVE 與 SKIPPED 為 `UNKNOWN`、TIMEOUT 為 `TIMEOUT`、ERROR 為 `TOOL_ERROR`，
FAIL 依關卡而定；`STATUS_OF_FAILED_STAGE` 中 `inductive` 為 `UNKNOWN`，但該關卡從不 FAIL），所以必要的 `inductive` 關卡沒有通過時，結果最好也只是 `UNKNOWN`。
所有必要關卡都 PASS 時：必要的 `wp` 關卡 PASS → `PROVED`（不變）；否則必要的 `inductive` 關卡 PASS 且 `cbmc` PASS →
`VERIFIED_INDUCTIVE`；否則 `cbmc` PASS → `VERIFIED_BOUNDED`（不變）。`VERIFIED_INDUCTIVE` 與 `VERIFIED_BOUNDED` 一樣是成功狀態（exit 0）。

確定性缺陷優先於不確定結果：例如 CBMC 超時但靜態分析找到空指標 → `STATIC_ANALYSIS_WARNING`，
因為已知缺陷是對使用者與修復代理最有用的資訊。

## 執行期間工作區被修改

關卡只讀快照。`verify`、`repair`、`run` 在記錄成功之前，把規格（正規化後的雜湊）與規格所列的每個檔案（位元組）與工作區比較，
驗證時不存在的檔案必須仍不存在（符號連結視同不存在，與建立快照時相同）；有任何不同時，該次執行的狀態是 `UNKNOWN`（exit 20），`changed_during_run` 與 `messages` 列出檔案。`verify/verification.json` 與
`verification.status`、`verification.exit_code`、`verification.reasons`、`verification.reason_codes` 仍是**快照**的判定，`verification.success` 為 `false`。失敗狀態不變。

生成（`generate`、`run`）在寫入之前比較要生成的檔案與第一次詢問模型之前的位元組：有任何不同時不寫任何檔案，以 `TOOL_ERROR` 結束，您的修改保留。
修復以初次驗證讀到的位元組為準：規格所列的檔案在修復開始前已改變時不執行任何回合（狀態仍是初次驗證的失敗狀態）；可編輯檔在修復期間改變時不寫回任何檔案，
修復後的原始碼留在 `verified-candidate/`；受保護檔在修復期間改變時批准失效，該回合之後不再執行其他回合。只有 `--no-write` 而未寫回的候選不做這項比較：它的成功只說明該候選，訊息也註明工作區未經驗證。

未偵測的缺口：最後一次比較之後的修改，包括寫回時比較與取代檔案之間的修改。要發佈的檔案應自行與 `verify --json` 的
`verification.source_hashes` 比對。之後執行的 `leanc report` 會再比較一次：檔案不同的成功執行顯示 STALE，
`current_status` 為 `UNKNOWN`，`summary.success` 為 `false`，exit 20。

## 「沒有反例」不等於成功

下列情況 CBMC 可能印出 `VERIFICATION SUCCESSFUL`，但 Lean C 回報 `UNKNOWN`：

* **unwind 不足**：`*.unwind.N` 失敗表示有路徑超過界限；在該界限下的「成功」不涵蓋整個輸入空間。
  提高界限需要新版本的已批准規格（修復代理不能改）。關卡自己選的較小界限不改變這個意義：只有展開斷言在這些界限下全部成立的執行才算成功，
  而且範圍說明會列出它們。
  若 CBMC trace 中該迴圈的最後幾次迭代只執行可編輯檔案的程式碼（不經過可能讀取新輸入的 harness 樁函式、標頭檔或函式庫模型，
  程式也沒有呼叫沒有本體的函式），而且寫入與前一次完全相同的值，失敗說明、階段摘要與修復訊息會附註
  「最後的迭代沒有改變任何東西」，提示先檢查迴圈是否有進展。這只是提示，不是不終止的證明；狀態與可否修復都不變。
* **vacuous harness**：assume 互相矛盾或程式在呼叫後無法到達（`exit`、無窮迴圈、`abort`），
  所有 assert 都「成立」但沒有意義。Lean C 以 `-DLEANC_VACUITY_CHECK` 重跑，`LEANC_REACH` 探針
  變成 `__CPROVER_assert(0, ...)`，必須失敗（= 可達）；成立 = 不可達 = vacuous。
  這次執行只判定探針（`cbmc --show-properties` 列出、`--property` 選取），其他斷言不再證明一次；清單無法讀取，
  或某個選取的探針沒有結果或無法判定（例如記憶體不足）時為 `TOOL_ERROR`。
  每個可編輯原始檔與 harness 在有無 `-DLEANC_VACUITY_CHECK` 時的前處理結果，除探針展開外必須相同，
  否則為 `TOOL_ERROR`（vacuity 執行看到的會是另一個程式）。前處理在任何 CBMC 執行之前各做一次
  （`SOURCE_DATE_EPOCH` 為執行開始時讀取的一次時鐘值），verify、coverage 與 vacuity 執行只讀這些寫入 `build/cbmc/` 的 `.i` 文字。
  含有 CBMC 可能讀法不同的列舉或位元欄位的單元改讀轉換後的副本（`verify_converted/`、`vacuity_converted/`）：CBMC 把列舉運算元當作 `int`，建置則用該列舉的整數型別，
  排在放不進 `int` 的列舉常數之後的常數與位元欄位的指定值，兩邊的型別也不同，所以這些運算元、常數與值外加上明確的轉換；初始化 `_Bool` 位元欄位的值也一樣（CBMC 只保留最低位元）。無法證明 CBMC 的運算與建置相同時
  （也包括 union 與其他值共用大括號的初始值、結果型別放不下運算元的溢位內建函式、當作數使用的位址、保留下來的指向傳回結構中陣列的指標、計算的 `goto`、迴圈條件或步進中的 `break` 或 `continue`，以及跳過宣告後仍使用該變數的 `goto` 或 `case`；`operand-types` 診斷，記在 `details["operand_problem"]`），
  原本會通過的關卡為 `TOOL_ERROR`（工具逾時則為 `TIMEOUT`），反例照常回報。CBMC 會算錯而使反例也不可信的寫法（沒有長度的陣列、其他大小可變的型別、靜態物件遺失或太晚設定的初始值、存到別處的初始值、改變複合常值、在函式內重新宣告、或在條件與參數列中定義的 struct、當作普通指標使用的 `va_list`、`nan("1")`）則不執行 CBMC，關卡為 `UNKNOWN`。專案之外的標頭中沒有任何程式碼會執行的 `static` 函式不會造成這個結果。
  這些單元中浮點值到整數的每個轉換都加上範圍檢查：NaN 或放不進該型別的值是反例（`COUNTEREXAMPLE_FOUND`）。
  CBMC 可能捨入錯誤的除法（次正規數除以 -0.5 與 0.5 之間的數）加上另一種檢查，不成立時是 `UNKNOWN`（`cbmc-limit` 診斷，`details["cbmc_limits"]`），不是反例；同時找到的反例照常回報。程式會執行到的組合語言敘述也一樣，因為 CBMC 略去它的作用。交給函式之後再次使用、或在函式持有期間以另一個名稱改變的 `va_list` 也一樣，因為 CBMC 不讓它前進（請用 `va_copy()`）。
  CBMC 無法計算某個運算式時會改用任意值，只輸出警告：判定所依據的執行或 vacuity 執行中有這樣的值時是 `UNKNOWN`（`cbmc-arbitrary-value` 診斷，`details["arbitrary_values"]`；`inductive` 關卡為 `INCONCLUSIVE`），既不是成功，也不是反例。
  CBMC 的檢查類別漏掉的錯誤（成員陣列與二維陣列一列的索引、除以 `-0.0`、位元組既非 0 也非 1 的 `_Bool`、寫入字串常值或 `const` 物件、要求 `unsigned-overflow` 時無號數的 `-x` 等，見規格格式的
  「CBMC 檢查類別」）也以加入的檢查回報為反例；不能加入檢查的寫法為 `TOOL_ERROR`（同一個 `operand-types` 診斷）。
  `cbmc --preprocess` 在前處理器失敗時仍以 0 結束：stderr 有 `PREPROCESSING ERROR` 行、輸出不是有效 UTF-8
  或沒有該原始檔本身的 linemarker 時為 `TOOL_ERROR`（inductive 關卡也一樣）。
  前處理文字中任何一行出現 `L`、`u`、`U` 或 `u8` 前綴常值（CBMC 的解碼與 clang 不同）時也是 `TOOL_ERROR`（inductive 關卡也一樣）。
  每個可編輯原始檔還會以編譯關卡的選項跑一次 `clang -E`（加上 `-dI` 與 include 清單）：clang 與 `cbmc --preprocess`
  依序進入的專案檔案不同（CBMC 未收到的引入搜尋選項、gcc 略過的標頭檔）時為 `TOOL_ERROR`；gcc 再次進入而 clang 略過同一檔案、
  且未輸出文字的進入不計。該單元的專案檔案自行寫入行標記（`#line`、GNU linemarker）時也是 `TOOL_ERROR`；
  作為引入搜尋路徑的檔案（header map）是 integrity 的 `TOOL_ERROR`。`compile.flags` 含強制引入
  （`-include`、`-imacros` 等）時，通過的 `cbmc` / `inductive` 關卡改為 `INCONCLUSIVE`（`UNKNOWN`）。
  之後逐記號比較兩邊文字中屬於專案檔案的行（每個可編輯原始檔與 harness；harness 由 `clang -E` 以 gnu 變體的標準與 `-D__CPROVER__` 讀取一次）。
  差異只有在 clang 把兩份文字編譯成相同的程式碼（`-O1`、不跑最佳化 pass、帶 sanitizer 檢測）時才接受；專案檔案定義或取消定義的巨集若被之後進入的專案外標頭檔
  讀取（特性測試巨集與 `NDEBUG` 除外），或專案檔案提到的函式對兩個工具不是同一個函式庫函式（只對 clang 定義 `_GNU_SOURCE` 時的 `strtol`），也要求相同的程式碼；否則 `cbmc` 關卡為 `INCONCLUSIVE`（`UNKNOWN`，原因代碼
  `project_text_differs`，`details.project_text`），反例仍是反例；`inductive` 關卡對它的 harness 做同樣的比較，有差異時為 `TOOL_ERROR`。
  `compile.flags` 含 CBMC 收不到、且未證明不改變所檢查程式的選項（`-ffast-math`、`-mfma` 下可融合的乘加等）時，通過的 `cbmc` 關卡
  也改為 `INCONCLUSIVE`，摘要指明該選項；反例照常回報。
  可編輯原始檔、受保護標頭檔或 harness 中的運算式，其結果取決於 C 未規定的求值順序（`x + next(&x)`：CBMC 與 clang、gcc 的順序不同），或初始值改變它所初始化的物件、賦值的結構字面值讀取可能已被取代的成員（`s = (struct pair){s.b, s.a}`）時，`cbmc` 與 `inductive` 關卡為
  `INCONCLUSIVE`，摘要與 `details.evaluation_order` 指出檔案與行號，反例仍是反例；只是兩個指標或索引可能指向同一位置時（`b->bytes[b->used++] = data[i]`）改為在每次執行中檢查，有執行讓兩者相遇才為 `INCONCLUSIVE`；clang 印不出完整的語法樹時，原本會通過的關卡為 `TOOL_ERROR`（逾時則為 `TIMEOUT`）。
  CBMC 不知道某個指標指向哪個物件（值為任意，只由假設或條件決定）時，經由它的寫入會消失，所以 `cbmc` 與 `inductive` 關卡為 `INCONCLUSIVE`。
  只因另一個指標可能為 `NULL` 而不知道物件時（`p->q->r` 之前有空指標檢查），或走訪記錄自帶文字的串列或樹、CBMC 還走到最後一筆記錄之後時，關卡會在每次存取前加上檢查並再驗證一次；檢查都成立時由該次執行給出判定，否則拒絕不變並指出行號；程式可能只寫入某個連結的一部分時也拒絕，並指出是哪一處（`details.links_may_be_cut`）。
  程式只寫入指標的一部分、之後又把它當作指標讀取時（`value.number = 0` 之後讀取 `value.text`），編譯出的程式讀到的位址與 CBMC 不同，原本會通過的 `cbmc` 關卡為 `INCONCLUSIVE`，摘要與 `details.pointer_parts` 指出讀取的行號；沒有人讀取的部分不影響判定，找這種讀取的那次執行沒有結果時為 `TIMEOUT` 或 `TOOL_ERROR`。
  `cbmc` 關卡的摘要與 `details.unknown_pointers` 指出該指標（交給 `memcpy()` 這類函式的，則指出呼叫的檔案與行號），反例仍是反例；只有當證明了每個指標的另一次執行沒有發現它時，它才不算反例，並在摘要中指明（語料 `ctl/ja7x`）。`inductive` 關卡拒絕每個由整數做出的指標（只有這些列在它的 `details.unknown_pointers`），以及經由可能是任意位址的指標（迴圈移動的、某條路徑上未指定值的）的寫入和重複讀取；
  這些只在摘要中指出檔案、行號與指標（在函式庫函式中則為該函式）。
  一般寫入從一個成員中間開始、到後一個成員結尾，在 CBMC 中會遺失位元組（`*(struct pair *)((char *)&m + 4) = p`）時，關卡以精確的寫入再驗證一次，note 指出行號，判定（包括反例）只取自含精確寫入的執行；
  改寫後仍遺失、或 CBMC 列不出它的寫入時，原本會通過的 `cbmc` 關卡為 `INCONCLUSIVE` 或 `TOOL_ERROR`（`details.store_problem`），反例仍是反例；`inductive` 關卡為 `INCONCLUSIVE`，摘要指出行號。
  快照中兩個檔案的修改時間落在同一秒時，integrity 為 `TOOL_ERROR`（gcc 會把位元組相同的 `#pragma once` 標頭檔當成已讀過）。
  規格列出的兩個檔案在專案中是硬連結時，integrity 也是 `TOOL_ERROR`（快照分別複製，`#pragma once` 標頭檔會進入兩次）。
  vacuity 文字中的每個探針位置都要在同一檔案、行與標籤上被 CBMC 回報，否則為 vacuous（`UNKNOWN`）；
  宣告 `__CPROVER_` 名稱（例如名為 `__CPROVER_assert` 的參數）的程式為 `TOOL_ERROR`。
  verify 執行之後，每個可編輯單元中 struct、union 的大小、成員位移、位元欄位位置與對齊，在 clang 的除錯資訊
  （`llvm-dwarfdump`）與 `cbmc --show-symbol-table` 之間必須一致；不一致（`record-layout` 診斷）、clang 的記錄佈局清單（另一次帶 `-fdump-record-layouts-complete` 的編譯）與除錯資訊不是一對一列出
  相同的記錄（定義在運算式內、參數列內或未被呼叫的 `static`/`inline` 函式內的 struct 或 union；包含 `<xmmintrin.h>`、`<emmintrin.h>` 這類
  SIMD 標頭檔的單元也在此列）、列出記錄的那次編譯失敗（對右大括號之後才寫 `packed` 的 struct 斷言其大小）、
  單元文字寫出 clang 自己宣告的記錄標籤（`__va_list_tag`、`__NSConstantString_tag`）、專案記錄只被一個工具列出、
  記錄無法歸屬到單一 CBMC 記錄（同名或同成員名稱的記錄佈局不同且無法以定義所在的行區分）、專案型別名稱無法由探針拼寫、
  除錯資訊中有 `_Atomic` 的 struct、union 或複數型別、
  `compile.flags` 改寫除錯資訊中的名稱（`-fdebug-prefix-map=`、`-gcodeview` 等）、目的檔不是 64 位元 x86-64 ELF（`-m32`、`-m16`）、除錯資訊無法歸屬或讀懂、CBMC 在探針文字上
  執行失敗，或缺少與 clang 同一 LLVM 主版本的 `llvm-dwarfdump` 時，原本會通過的關卡為 `TOOL_ERROR`（CBMC 檢查的會是另一種物件大小）；
  本步驟的某次工具執行逾時則為 `TIMEOUT`；
  這個步驟只會拿掉「通過」：同一次執行中找到的反例照常回報（`COUNTEREXAMPLE_FOUND`），其他原因造成的 `UNKNOWN` 維持不變
  （例如包含 `<immintrin.h>` 的單元），佈局問題記在 `details["record_layout_problem"]`；佈局有差異時，該反例是按 CBMC 的佈局算出的，與沒有本步驟時相同。
  受保護標頭檔中由 harness 與可編輯程式碼（或兩個可編輯檔）共同編譯的外部定義，在各單元符號表中的型別與值（連同它用到的檔案內區域名稱與型別）必須相同，
  且它用到的非 `const` 檔案內區域物件（或它指向的非 `const` 複合字面值）不得被其他程式碼使用；否則原本會通過的關卡為 `TOOL_ERROR`（診斷 `shared-definition-differs`，`details["shared_definition_problem"]`），反例同樣照常回報。
  一個檔案私有的名稱（`static`、用到的 `typedef`、帶本體的 `extern inline`）與另外兩個檔案共用的外部名稱相同時，Lean C 讓該檔案在另一個檔案之後才連結，共用的物件便保持完整；
  沒有這樣的順序時（私有名稱互相形成環，或名稱屬於歸納 harness），關卡在任何分析之前以 `TOOL_ERROR` 停止（`cbmc` 關卡附診斷 `private-name-splits-shared-one`；兩個檔案共用以 `leanc_` 開頭的名稱時為 `shared-name-of-lean-c`）：此時每個值都不可信，所以不回報反例。
  各檔案對同一函式或物件的宣告型別不相容（包括以 `float` 呼叫參數為 `float` 的舊式定義，它收到的是 `double`；診斷 `incompatible-declarations`，`details["declaration_problem"]`），或物件在定義處為 `const` 而另一個檔案的宣告不是（診斷 `const-object-declared-without-const`，`details["constant_object_problem"]`）時，
  原本會通過的關卡為 `TOOL_ERROR`；反例照常回報，型別不相容時一併說明。結構的對齊（超過 8 位元組）也要相同，以值傳遞時它決定引數的位置。未比較：`volatile`、`_Atomic`、`packed` 與物件本身的對齊。
  歸納關卡以工具錯誤給出同樣的文字，不附這些診斷代號。呼叫方式屬性（`ms_abi` 等）只寫在部分宣告中時，兩個關卡都是 `UNKNOWN`（診斷 `symbol-name`）。
  關卡原本會通過時，最後還要核對專案文字（可編輯單元與 harness）中每個 `sizeof`、`_Alignof`、`__alignof__` 與 `offsetof` 的值：clang 與 CBMC 算出
  不同的常數（例如 `sizeof(va_list)` 為 24 與 8；`constant-agreement` 診斷）、clang 算不出常數（harness 中變長陣列的大小、或那裡下標為變數的 `offsetof`）或運算元範圍無法判讀時為
  `TOOL_ERROR`，工具逾時為 `TIMEOUT`；結果記在 `details["constants"]`，問題記在 `details["constant_problem"]`。
  佈局、列舉、`compile.flags` 選項、共用定義、宣告的型別、`const` 物件、依賴可編輯檔的 harness 與大小常數中有數項同時使關卡不能通過時，摘要逐一列出，結果取第一項的（依此處的順序）。
* **已批准檔案不得依賴可編輯檔**：`cbmc`、`inductive`、`sanitizer` 與 Lean 測試向量於只含受保護檔的 `approved/` 目錄中再讀一次 harness 或再編譯一次驅動程式；
  前處理文字或目的檔不同、或其中任一個進入可編輯檔（或以經過 `/proc`、`/dev` 的路徑進入任何檔案；harness 經過 `/proc`、`/dev` 時，完整性關卡（`STATIC_ANALYSIS_WARNING` 或 `TOOL_ERROR`）或 `cbmc` 的文字比對（`UNKNOWN`）先得出結果）時，原本會通過的關卡為 `TOOL_ERROR`，逾時為 `TIMEOUT`。測試失敗、反例與 `UNKNOWN` 不受影響，但此問題仍以 `editable-dependence` 診斷列出，除非關卡在這項比對之前就已停止（例如契約檔被拒絕）；
  編輯可編輯檔無法消除它（連結問題 `driver-bindings` 亦同），所以各關卡把它與 harness 自身的讀法差異、會指定的條件、只由其假設選定物件的指標一併列在 `details.approved_file_problems`：第一次驗證已有這種問題時，`run` 與 `repair` 不呼叫 provider；到後續回合才出現時寫入該回合的 `note`，修復就此結束。
* **驅動程式必須使用自己的定義**（C，Linux）：連結後的測試程式把已批准驅動程式定義的名稱綁定到其他程式碼、或有連結器腳本參與連結時，原本會通過的 `sanitizer` 關卡與 Lean 測試向量為 `TOOL_ERROR`；
  無法讀取連結對映時也是。integrity 關卡編譯驅動程式的時限為 `compile.timeout_s`；各關卡的連結與上述檢查另外共用一個 `compile.timeout_s`，逾時為 `TIMEOUT`。
* **harness 的條件會指定**：`assert(rc = E)`、`LEANC_ASSUME(n = 8)` 改寫物件而不是比較它。harness 或不可編輯的標頭檔中的這種條件是 `harness-condition-assigns`
  診斷（`details.assigned_conditions`、原因代碼 `harness_condition_assigns`），關卡不會 PASS；找到的反例照常回報。inductive harness 中是 `ERROR`。
* **harness 以結束回報失敗**：CBMC 在 `abort()`、`exit()`、`_Exit()` 處不出聲地結束路徑，也不理會 `main()` 的傳回值，所以 Lean C 在 harness 的文字（包括它使用的受保護標頭檔）中檢查它們：
  `abort()` 與非 0 狀態是反例（`reported-failure`），`exit(0)` 與 `return 0` 排除該輸入。在 `inductive` 關卡中，`main()` 最後的 `return` 的非 0 值是未證明的性質。
  `details.claims_of_the_approved_files`（`cbmc` 與 `inductive` 關卡）是 CBMC 檢查的主張數（受保護檔案中的斷言與失敗的結束）；為 0 時驗證範圍寫明錯誤的結果不會被回報，狀態不變。
* **沒有 `return` 就結束的函式**：有執行到達一個有傳回值的函式的右大括號，或其中沒有值的 `return;` 時，關卡為 `INCONCLUSIVE`（診斷 `missing-return`），不是反例：C 只在呼叫者使用該值時才稱之為未定義行為。由 CBMC 判定，所以 harness 排除掉的輸入不算。
* **`NDEBUG` 與測試驅動程式**：`compile.defines` 或 `compile.flags` 定義 `NDEBUG` 時，測試驅動程式與 Lean 向量驅動程式以 `-UNDEBUG` 編譯，可編輯原始檔不變。受保護標頭檔因此有不同的程式碼、或驅動程式用到的巨集因此不同時，
  `sanitizer` 關卡為 `INCONCLUSIVE`（Lean 測試向量為 `TOOL_ERROR`），診斷 `driver-assertions`，並列在 `details.approved_file_problems`。
  專案檔案自己定義 `NDEBUG` 時，再讀一次以另一個名稱代替它的副本：驅動程式或 harness 的某一行，或它們會執行到的專案標頭檔函式的某一行因此不同，就沒有成功；
  `cbmc` 與 `inductive` 關卡的診斷是 `harness-assertions`（`details.switched_off_assertion`）。
* **沒有任何執行到達的程式碼**：`cbmc` 關卡通過時另跑一次 `cbmc --cover location`，在驗證範圍（assumptions）中列出可編輯原始檔與 harness 檔中「至少」哪些函式從未進入、
  哪些行含有從未到達的程式碼。這只是揭露，只有一種情況改變狀態：它顯示沒有任何執行進入 `target.function` 時（`details.target_entered` 為 `false`，診斷 `target-never-entered`），或 `main()` 根本無法呼叫目標時（不需要這次執行），關卡為 `INCONCLUSIVE`（`UNKNOWN`）；沒有答案時範圍說明寫明不知道是否進入目標。harness 中到不了的斷言「成立」只是因為沒有執行去計算它，但關卡不拒絕它（正確的函式可能從不走錯誤路徑，而證明一行不可到達可能比整個驗證更久）。
  每一行只看其中最先的程式碼，所以寫在一行上的 `if (rc != OK) assert(..);` 不會列出。同樣不會列出：阻斷所有路徑的假設之後的程式碼、與函式右大括號同在一行的程式碼、沒有任何地方引用的 static 函式、帶有 `__CPROVER_HIDE` 標籤的函式、標頭檔中的斷言。執行失敗、逾時（時限為 verify 執行所用的 CPU 時間，至少 3 秒；verify 執行動用過第二個 SAT 求解器時為完整的 `timeout_s`）時寫明 not determined。
* **原生重放**：`cbmc` 關卡將要通過時，最後把 CBMC 自己選出的輸入（涵蓋各程式碼區塊的路徑與到達探針的路徑），以及它們的 512 個改動過的副本，再加上每個條件兩種值的輸入，放到編譯後的程式（已批准的 harness，
  ASan；加上可編輯原始檔，ASan 與 UBSan）中執行；CBMC 所選的輸入另在不內嵌函式的第二個程式中執行；`compile.flags` 含有最佳化等級時，每個執行到底的輸入與副本再於第三個程式中執行一次，其中可編輯原始檔完全照專案的方式編譯（compile 關卡的目的檔，沒有 sanitizer；`details.native_replay.own_build`，其中 `runs_not_kept` 是輸入太大而沒有保存、因此沒有再執行的次數），只在那裡失敗的檢查同樣使關卡成為 `INCONCLUSIVE`。前 256 個副本隨機改動，其餘由程式所做的整數比較選出（使兩側相等或相差一的輸入值）；隨機數由 harness 檔的雜湊值開始，所以相同的執行嘗試相同的副本；被假設拒絕的副本丟棄並計數，其餘每一個都在 CBMC 的結果涵蓋之內
  （關卡只在 unwinding assertions 都成立時通過，所以沒有任何被接受的輸入會超出展開上限）。斷言失敗、ASan 回報錯誤、以 SIGABRT 之類的訊號或非 0 結束狀態結束，表示 CBMC 與編譯後的程式不一致，UBSan 回報錯誤表示可編輯程式碼有 CBMC 沒有回報的未定義行為；兩者都使關卡改為 `INCONCLUSIVE`（`UNKNOWN`），診斷 `native-replay` 寫明輸入值與位置；
  CBMC 只用編譯後的程式不會有的值才到達的 `LEANC_REACH`（它自己的路徑在編譯後的程式中停在某個假設，也沒有其他執行到得了）同樣使關卡成為 `INCONCLUSIVE`；harness 假設了某個位址的值，或 inductive harness 用到非 `const` 的靜態物件（那裡從任何值開始，重放從初始值開始）時不作此判斷。
  其他結局（逾時、超過記憶體上限、假設不成立、配置失敗、無法照 CBMC 的選擇提供的值）只計入「not completed」，不改變狀態。重放只會讓結果變差，而且只是證據：驗證範圍（assumptions）寫明有多少輸入與副本執行到底、有多少副本由比較選出，一個都沒有時也明說。`inductive` 關卡通過之前也對 inductive harness 做同樣的重放：
  它的結論涵蓋該 harness 的 `main()` 的每一次執行，所以在編譯後的程式中失敗的輸入同樣使關卡成為 `INCONCLUSIVE`（沒有失敗報告，不是反例；`details.native_contradiction`）。修復不能只靠修改迴圈契約越過它：開始時已有這種失敗就不請求提供者，
  回合中出現時結束只能修改契約的回合，同一份 C 程式碼也不會換一份契約再驗證。
* **CBMC 也必須有的執行**：重放之後，`cbmc` 關卡在 CBMC 的公式中尋找其中最多 16 次執行到底的執行：同樣的 `nondet_*` 值，而且直到 `main()` 結束，harness 斷言中與它的變數在探針處同樣的數值、同樣多個。少了一次就是 `INCONCLUSIVE`（`UNKNOWN`），診斷 `native-path` 寫明輸入，以及 CBMC 沒有算出的第一個數值與它的位置，
  因為 CBMC 的結論涵蓋每一次執行。`details.native_paths` 為 `compared` / `missing`，或以 `not_compared` 寫明為什麼沒有比較（沒有數值可比、編譯後的程式沒有規定任何一個數值、太耗時、探針的執行達到上限、沒有重放），這不改變狀態。
  專案把結構或指標的位元組當作數值檢視時（`memcpy`、型別轉換、union），少了的執行先以同樣的輸入在第三個程式中重複 16 次（未設定的記憶體為零，堆疊、堆積與靜態物件位於其他位址）：會改變的數值（初始化之後結構的填充位元組與未命名的位元、複製到位元組中的位址、由位址算出的數值）列在 `details.native_paths.not_fixed`，不比較；其餘的再找一次，仍然少了才成為 `INCONCLUSIVE`。
  不比較的數值：指標、`long double`；探針處變數中的列舉、位元欄位、union 成員、`register` 變數、標籤有兩個定義的 struct、型別以 `typeof` 寫出的元素、陣列第 8 個之後的元素與第 32 個之後的數值；一次執行中第 128 個之後的數值；harness 看不到的數值。
* **反例的輸入也重放**：`details.counterexamples_natively` 與每個反例的說明寫明編譯後的程式用同樣的輸入是否也失敗；重放檢查不到的性質（記憶體洩漏、無號溢位、轉換、同一物件內越過成員陣列、浮點溢位、NaN、指標運算、列舉範圍，以及 harness 自己程式碼中的溢位、除法、移位與索引）不寫「不失敗」。狀態仍是 `COUNTEREXAMPLE_FOUND`：從未設定的記憶體、sanitizer 不回報的未定義行為，或 CBMC 算錯的值，都可能使編譯後的程式不失敗。
* **沒有探針 / 停用 vacuity 檢查**：無法排除 vacuity，因此只能是 `UNKNOWN`。
* **inductive 關卡**：只有在每個契約都對應恰好一個 CBMC 迴圈且五個迴圈性質類別（`loop_invariant_base`、`loop_invariant_step`、
  `loop_decreases`、`loop_assigns`、`loop_step_unwinding`）都成立、所有性質都成立、而且 vacuity 執行到達每個 `LEANC_REACH`、
  每個 claimed 函式入口的 `leanc_function:<f>`、每個帶契約迴圈本體的 `leanc_loop:<file>:<line>` 與每次 claimed 呼叫之後的
  `leanc_return:<f>` 探針時才 PASS。DFCC 之後仍沒有契約的迴圈（CBMC 函式庫之外；harness 的迴圈只算帶契約的迴圈會執行的，它不能有契約，要由人改寫該 harness 函式）是 `loop_without_contract`，
  CBMC 不會執行（展開它只會得到有界的結果）。未成立的性質從任意狀態出發，可能在真實執行中無法到達，所以是 kind `unproved`、
  原因代碼 `inductive_step_failed` / `suspected_non_termination` / `unwind_insufficient` / `unmodelled_callee` / `property_unproved`，
  永遠不是反例。

## `VERIFIED_BOUNDED` 不涵蓋的事

報告以 `assumptions`（前三項）與 `limitations`（後兩項）說明以下各點；它們不影響判定：

* **程式中的假設**：從 `cbmc --preprocess` 輸出的文字（插入列舉與位元欄位的轉換之前）列出 harness 單元的每個 `LEANC_ASSUME` / `__VERIFIER_assume`（`details.harness_assumptions`），作為涵蓋狀態的上界。
  可編輯原始檔前處理後含有的假設（來自受保護標頭檔的巨集或 inline 函式，或 `compile.defines`）另列一條（`details.editable_assumptions`）；
  其中只有 CBMC 讀得到的（例如 `#ifdef __CPROVER__` 之下的巨集）是兩個工具的專案文字不同，`cbmc` 關卡因此為 INCONCLUSIVE；
  無法分類的位置（包括以 asm label 或 alias 屬性取得這個名稱的函式，這種第二個名稱也使關卡為 INCONCLUSIVE）使該條寫成「not listed」。`verification.input_bounds` 只照原樣寫出，沒有與 harness 比對。
* **可編輯程式碼的靜態狀態**：可編輯原始檔定義非 const、靜態儲存期的物件或使用 `errno` 時（`details.static_state`），逐一列出名稱與位置。這些物件在呼叫之間保留值，
  而結果只涵蓋 harness 所做的呼叫順序，從它們的初始值開始（`errno` 為 0）。
* **函式庫函式**：以 Lean C 自己的模型而非 CBMC 的模型回答的函式逐一列出（`details.library_models.own`）；CBMC 弄錯堆積區塊的大小或該次執行失敗，而以位元組陣列重跑時，或改用每種大小各一個的區塊重跑時，
  `details.notes` 有說明。模型的範圍與已知缺口見
  [trust-model.md](trust-model.md) 的「函式庫模型」。
* **未對齊的存取（未偵測）**：`cbmc` 與 `inductive` 關卡沒有對齊檢查。經由沒有對齊其型別的指標存取（`*(const int *)(buf + 1)`）是未定義行為，
  只有 UBSan 會回報，而且只在測試或原生重放執行到的輸入上。需要對齊的向量載入目前會被拒絕，但只是記錄佈局比對的副作用。
* **讀取未初始化的記憶體（未偵測）**：CBMC 給這種值一個任意值，讀取本身不回報（只有依賴該值的檢查會失敗）；ASan、UBSan、LSan 不偵測它
  （沒有使用 MemorySanitizer）；`wp` 也不檢查。靜態分析器只找得到其中一部分。
* **其他未偵測的未定義行為**：在比較中使用已釋放指標的值；傳入的元素少於 `int a[static 4]` 所要求的數量；所有編譯器都同樣摺疊的常數溢位（`case` 標籤、陣列大小）；沒有 `va_end` 的 `va_start`。

## `VERIFIED_INDUCTIVE` 的範圍

`verification.json` 的 `assumptions` 逐條列出範圍（`inductive` 階段的 `details.assumptions` 與 `details.scope`），報告與
`leanc --help` 的說明也陳述同一個範圍：

* **已證明**：受保護的 inductive harness 中照原樣撰寫的 `main()` 的每一次執行，每條路徑最多一次 claimed 呼叫，都滿足在該路徑上
  執行到的 harness 斷言，且沒有強制檢查類別（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、
  `undefined-shift`）的違反；列出的每個帶契約迴圈（`file:line`）以歸納法證明；claimed 函式與 harness 假設（`LEANC_ASSUME`
  與 `__VERIFIER_assume`）逐條列出。
* **harness 的強度**：列出的 `LEANC_ASSUME` 只是涵蓋狀態的上界。宣告的初始值、最後一個 `LEANC_ASSUME` 之前的寫入、
  `main()` 第一次 claimed 呼叫之後的寫入（包括下一次 claimed 呼叫之前的寫入）、`main()` 沒有直接呼叫 claimed 函式時其中的
  任何寫入、包住斷言的分支與 helper 函式都會進一步縮小涵蓋的狀態，且不回報（未偵測的缺口）。結論只和 harness 斷言一樣強，
  批准者必須審查整個 harness。
* **未證明**（只有有界 CBMC 結果）：沒有被 claim 的函式、harness 照原樣到不了的狀態、`verification.checks` 與
  `contract.safety` 中額外的檢查類別（例如 `unsigned-overflow`）。
* **模型假設**：`memcpy`、`memmove`、`memset` 由模型取代（檢查範圍後讓目的內容變成任意值）；非 const 的 static 物件從任意值
  開始；記憶體配置永不失敗（`verification.malloc_may_fail: true` 與本關卡一起使用會被拒絕）。
* **已知缺口（D8，未偵測）**：離開成員陣列但仍在同一物件內的存取，程式經由存在記憶體、整數、靜態變數或位址被取用的變數中的指標，經由
  轉成 struct 指標（或同一變數的另一個值如此轉換）的指標，經由函式指標或可變引數傳遞的指標，或在含複合字面值的運算式中讀寫元素時不會被
  回報；經由函式指標呼叫的函式庫函式，以及經由程式當作數字改動（在 union 中）的指標的函式庫呼叫也不會；經由存在記憶體中的指標呼叫 `strcat` 與 `strncat` 以外的函式庫函式時，若程式把它當作 struct 指標讀取，或也存有一個由別的東西
  （整個 struct 的位元組、union 的另一個成員）做出、指向同一陣列的指標，或呼叫由陣列的末端開始而另一個存起來的指標也指向該處，也不會；由表格的一列走到
  另一列、經指標到達的 struct 的最後一個陣列的末端、離開不是陣列的成員的存取（`memcpy(&p->count, s, 8)`）也一樣；有界的 `cbmc` 關卡也一樣（`s.a[i]`、`p->a[i]`、`*(p->a + i)`、`q = p->a; q[i]` 與函式庫呼叫以陣列檢查，經由參數或函式傳回值也是）。
* **第二道檢查的範圍**：關卡即將通過時，CBMC 不帶契約檢查同一個連結後的程式，迴圈在 `verification.unwind` 處截斷，最多約 10 秒。失敗的檢查是真實的執行，
  會取消成功；沒有失敗或沒有答案都不算證據，超過該界限才出現的錯誤它看不到。
* **已知缺口（D20，fail closed）**：呼叫含迴圈的函式庫模型（`strlen`、`strcmp`、`strncmp`、`strcasecmp`、`strncasecmp`、`strcpy`、`strncpy`、`strcat`、`strncat`、`strchr`、`strrchr`）會使迴圈契約的
  寫入集檢查失敗，這種程式碼永遠無法通過本關卡（`INCONCLUSIVE`）；請把該迴圈寫在自己的程式碼中並給它契約。
* **不是 `PROVED`**：`PROVED` 只來自必要且通過的 `wp` 關卡。

## 證明修復（V2 與 inductive）

若 `UNKNOWN` 的**唯一**原因是 `wp` / `lean` / `inductive` 關卡 INCONCLUSIVE（證明義務尚未完成），而其他所有必要關卡都 PASS，
修復迴圈進入「證明修復」：AI 可以加入 loop invariant / loop variant、static helper 的契約、`assert`、Lean 證明，
但不能修改受保護的契約、模型與定理敘述。候選碼只有在仍然只剩證明義務、且未證明的目標嚴格變少（沒有新增）時
才被接受。`wp` 關卡的 `details.compile_flags.not_applied` 非空，或 `details.model_gaps` 有缺口不在可編輯檔案中時，不進入證明修復（修改程式碼無法讓該關卡通過），
修復迴圈直接回報原狀態。`compile.flags` 中有只看規格就能判定會排除已驗證結果的選項（例如 `-ffast-math`）時，`run` 與 `repair`
不呼叫任何 provider：`run` 需要產生程式碼時以 `UNKNOWN` 停止，修復則回報驗證所得的狀態，訊息指明該選項。第一次驗證的 `cbmc`
關卡已測得某個選項改變所檢查的程式（或無法比較）時，修復同樣不呼叫 provider；若到後續回合才測得，原因寫入該回合的 `note`。

`inductive` 關卡也是證明關卡。只剩證明關卡未通過、且其中包含 `inductive` 的回合只能修改 `inductive.contracts`
（迴圈契約檔）：改動其他任何檔案，包括 C 原始碼，在驗證前就被拒絕（`CONTRACTS_ONLY_ROUND`），否則模型可以用「把長度夾小」
這類修改換取歸納證明。沒有契約能解決的問題（未規定的求值順序、由整數做出的指標、`details.unchecked_loop_state` 列出的、CBMC 看不見的迴圈狀態）
不開始這種回合：程式碼要由人修改。另外，`inductive` 關卡在修復開始時不是 PASS 時，**任何**回合中 C 程式碼（`inductive.contracts` 以外的
可編輯檔）與修復開始時不同、而且通過 `inductive` 關卡的候選，在驗證後被拒絕（`INDUCTIVE_CODE_EDIT`）：不接受、不寫回，原始碼
保存在 `repair/round-<n>/blocked-candidate/` 供人審查；代價是正確的程式碼修正也要由人套用。判定 inductive 證明修復的進展時，
`inductive` 階段的原因代碼（數字以 `#` 取代；不含行號、`way out:` 之後的解決辦法與原生重放所用的輸入）與失敗一起比較；修復 prompt 附上失敗的迴圈類別與位置、被拒絕的子句與原因。
這些規則只限制修復代理：人寫的、在大尺寸下放棄正確性的程式碼，在弱 harness 下仍可能得到 `VERIFIED_INDUCTIVE`。

## 原因代碼（`reason_codes`）

`VerificationResult.reason_codes`（`verification.json`、`--json` 的 `verification.reason_codes`、Markdown 報告的「Reason codes」）
在成功狀態下為空。否則由未通過的必要關卡導出（`SPEC_UNAPPROVED` 時只看 spec 階段；沒有未通過的必要關卡時看 `cbmc` 階段），每項為
`{code, stage, location, detail}`。有具體代碼的 INCONCLUSIVE 關卡只列具體代碼；其他結果先列通用代碼：FAIL → `gate_failed`、
SKIPPED → `gate_skipped`、TIMEOUT → `gate_timeout`、ERROR → `tool_error`、沒有具體代碼的 INCONCLUSIVE → `gate_inconclusive`。
具體代碼：`unwind_insufficient`、`vacuous_harness`、`vacuity_unchecked`、`unmodelled_callee`、`undeclared_function`、`harness_condition_assigns`（`inductive` 關卡為 `ERROR` 時也列出）、
`project_text_differs`（clang 與 CBMC 或 Frama-C 讀到的專案文字不同；`wp` 關卡為 `ERROR`，另有 `tool_error`）、`property_unproved`、`frama_c_model_only_proof`（WP 在 Frama-C 模型下全部證明，但有未套用的 `compile.flags` 項目），以及只由
`inductive` 關卡產生的 `inductive_step_failed`、`suspected_non_termination`、`contract_rejected`、`loop_without_contract`；
`no_formal_gate` 表示 `UNKNOWN` 的規格既沒有 `cbmc` 關卡也沒有必要的 `wp` 關卡。`inductive` 關卡自己在 `details.reason_codes`
提供代碼，其他關卡的代碼由既有的階段資料導出。

## 沒有形式化關卡的規格（C++20）

C++ 規格不能使用 cbmc / wp；可用 compile / static_analysis / sanitizer / lean（+ 強制 integrity）關卡，最佳結果是誠實的 `UNKNOWN`。
修復迴圈把「所有必要關卡通過」當作目標並寫回程式碼，但狀態維持 `UNKNOWN`，訊息明確說明「NOT formally verified」。

## 修復與不確定狀態

只有確定性失敗（`COMPILE_ERROR`、`COUNTEREXAMPLE_FOUND`、`RUNTIME_TEST_FAILED`、
`STATIC_ANALYSIS_WARNING`）與上述證明修復的 `UNKNOWN` 會進入修復迴圈。其他 `UNKNOWN`、`TIMEOUT`、`TOOL_ERROR`、
`SPEC_UNAPPROVED` 需要人類決策（新規格版本、調整工具、批准），修復迴圈直接回報原狀態。

修復過程中，候選碼只有在以下情況被接受為「改善」：達到成功狀態；或所有必要關卡通過（沒有形式化關卡的規格，
狀態仍為 `UNKNOWN`）；或證明修復中符合上述規則；或仍為確定性失敗且
排名更好；或狀態相同但失敗數嚴格減少且沒有引入新失敗（以不含行號的指紋做多重集合比較，
所以只是讓剩下的缺陷換了行號不算「引入」）。先前的失敗只有在它的關卡於候選碼下仍有完整判決時才算「已修正」：該關卡 PASS、檢查完整的 FAIL，
或是 `wp` / `lean` / `inductive` 為 INCONCLUSIVE 且至少列出一項失敗。關卡沒有執行、`ERROR`、`TIMEOUT`、INCONCLUSIVE 的 `cbmc`、
沒有列出任何失敗的 INCONCLUSIVE 證明關卡，或留下未檢查部分的 FAIL（測試程式無法建置、有檔案逾時或工具出錯、有完整性檢查無法執行、CBMC 有未決或捨棄的
性質、有測試案例沒有判決），都不算修正了任何東西；同一規則決定回合紀錄的 `fixed_failures`、改善判定與下一個
prompt（`inductive` 的原因代碼只要關卡沒有 `ERROR` / `TIMEOUT` / `SKIPPED` 就計入）。此外，任何先前得到確定判決（PASS/FAIL）的必要關卡
在候選碼下變成 INCONCLUSIVE / TIMEOUT / ERROR / SKIPPED，或新增 unwind / vacuity 失敗，候選碼一律被還原：
讓程式變成不可驗證永遠不算改善。

提早停止：修復回合中，每個關卡執行後，若剩下的關卡得到任何結果都無法讓候選碼被接受，它們不執行（`SKIPPED`，摘要寫明候選碼
已被排除）。這種候選碼一定被還原，所以判定不變；回合的狀態只反映已執行的關卡，例如 `RUNTIME_TEST_FAILED` 而不是
`COUNTEREXAMPLE_FOUND`，回合說明列出未執行的關卡。

例外：候選碼讓 `integrity` 由未通過變為通過時，即使隨後解鎖的關卡（sanitizer、cbmc、inductive、wp、lean）找到反例、
使狀態排名變差，也算改善；前提是候選碼仍為確定性失敗、沒有上述退化，而且先前已執行的關卡
（`compile`、`static_analysis`）沒有失去 PASS、也沒有新增失敗。
