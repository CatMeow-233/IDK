# 信任模型（Trust Model）

> 程式碼是否正確，不能只由生成程式碼的 AI 自己判斷。

Lean C 把所有產物分成三類：

| 類別 | 例子 | 誰可以寫 | 如何保護 |
|---|---|---|---|
| **可信任**（trusted） | 已批准的 `spec.yaml`、CBMC harness、inductive harness、可信測試 driver、介面標頭 | 只有人類（審查後 `leanc spec approve`） | 語意雜湊 + 檔案 SHA-256 + HMAC 簽章；每次驗證前在快照上重新檢查 |
| **不受信任的候選**（untrusted） | AI 規格草案、AI harness 草案、AI 生成/修復的 C 原始碼、迴圈契約檔 | LLM provider（經政策檢查後） | 只能寫入 `sources.editable`（修復時也包含 `lean.proofs` 與 `inductive.contracts`）；內容政策；沙箱執行 |
| **獨立裁判**（judges） | Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC（opt-in 的 inductive profile 另用其 goto-cc 與 goto-instrument）；`llvm-dwarfdump`（讀出 clang 編譯出的記錄佈局，供 `cbmc` 關卡與 CBMC 的佈局比對）；`cadical`（CBMC 的 SAT 求解器卡住時代它回答） | — | Lean C 只解析其輸出，不採信 LLM 的任何「已正確」說法 |

各關卡針對工具差異的規則只在量測過的版本上成立。`inductive` 關卡拒絕 CBMC 5.95.1 以外的版本；`cbmc` 與 `wp` 關卡在其他版本上仍可通過，但報告的假設
（`cbmc` 另有 `unmeasured-cbmc-release` 警告診斷）與 `leanc doctor` 會寫明該關卡只在 CBMC 5.95.1（`TESTED_BOUNDED_CBMC`）、Frama-C 33.0（`TESTED_FRAMAC`）上量測過。

`cbmc` 與 `inductive` 關卡的每個「成立」都依賴一個 SAT 求解器回答「無解」，沒有證明核對這個回答：平常是 CBMC 內建的 MiniSat，它卡住時是
CaDiCaL（`MEASURED_CADICAL`：2.1.2 或 1.7.3）。vacuity 檢查則依賴相反的回答「有解」：探針有執行到達。CaDiCaL 以自己的選項把找到的每個解代回公式核對
（`EACH_SOLUTION_IS_CHECKED`），MiniSat 沒有這樣的核對；CBMC 也不檢查外部求解器的解是否列出每個變數的值，所以一個印出 `s SATISFIABLE`、以 10 結束卻不列出值的求解器會讓空洞的 harness 通過。
CBMC 只看外部求解器印出的 `s UNSATISFIABLE` 一行，不檢查它的結束碼，所以 Lean C 另外要求：CBMC 正常結束、
有完整的結果，而且每個 `UNSATISFIABLE` 都伴隨結束碼 20、每個 `SATISFIABLE` 都伴隨 10，並且「全部成立」不與另一次執行（被暫停或停下的）已經找到的解矛盾；否則這次執行不算，由使用 CBMC 自己求解器的執行決定。CBMC 經由
shell 啟動求解器而沒有把 `;` 等字元加上引號，所以路徑只能含字母、數字與 `_./+@,-`，暫存檔只放在沙箱的 `/tmp`，沒有沙箱時放在 `/tmp` 下的新目錄 `leanc-second-run-*`（`leanc` 被 SIGTERM 或 SIGKILL 終止時可能留下）。

## 批准紀錄

`leanc spec approve <spec> --by <name>` 會：

1. 以 pydantic 驗證規格（未知欄位、重複鍵、路徑穿越、editable/受保護重疊 → 拒絕）；
2. 計算規格的**語意雜湊**（正規化後的 JSON；註解/排版變更不影響，任何欄位變更都會改變）；
3. 計算每個受保護檔（harness、inductive harness、測試 driver、標頭）的 SHA-256；
4. 寫入 `.leanc/approvals/<spec_id>.json`（`current` + `history`），並以存放在**工作區外**的金鑰
   （`$LEANC_HOME/approval.key`；`LEANC_HOME` 預設為 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`；權限 0600）計算 HMAC-SHA256 簽章。

版本規則：內容與目前已批准內容不同時，`version` 必須嚴格遞增；相同內容可重複批准（冪等）。
`leanc spec status` 會顯示自上次批准以來的欄位層級差異。

### 審查畫面：已批准程式從可編輯程式碼取得的名稱

互動式 `leanc spec approve`（未加 `--yes`）在確認提示前顯示審查畫面；`leanc spec review <spec>` 顯示同一畫面但不批准任何東西
（列表完整或不適用時 exit 0，有已批准程式未被讀取時 exit 30；有 `inductive` 區段的 C spec 一律 exit 30，因為 inductive harness 從不讀取；C++ spec 不計算列表，exit 0）。畫面依連結層名稱（函式與物件的外部名稱；不含巨集、型別、檔案內區域名稱）依程式列出三類列：

* 已批准程式（harness、原生驅動程式）使用、連結進該程式的已批准檔案都沒有定義、也不是函式庫名稱的名稱：在該程式中只有可編輯程式碼（AI 撰寫的部分）能定義它們（依程式判斷，另一個已批准程式可能自己定義同一名稱）；
* 原生驅動程式只以非強定義形式定義的名稱（`nm` 類型不是強定義 `T`、`D`、`B`、`R`，不是區域字母 `a b d g n p r s t`，也不是未定義的 `U`、`w`、`v`；
  例如弱定義 `W`/`V`、common `C`/`c`、unique `u`、間接 `i`/`I`、絕對 `A`、未知字母）：連結時可編輯程式碼中的強定義會取代驅動程式自己的定義（弱定義、common）或與之衝突，完整性關卡拒絕這樣的可編輯定義；
* harness 在 harness 檔以外的檔案（通常是受保護標頭檔）中定義的外部名稱：可編輯程式碼也能編譯同一定義，CBMC 對兩者只保留一個本體。
  cbmc 關卡比較該定義在兩個單元中的含義，不同時不會通過（見下方「關卡的對應檢查」）。

目標函式總是第一列。已批准程式從這些名稱得到的，就是或可能是可編輯程式碼定義的內容：harness 或驅動程式若拿目標函式與其中一個名稱比較，可能比較的是可編輯程式碼與可編輯程式碼。

* 只用於顯示：不阻止批准，不改變批准紀錄、帳本或 `spec approve` 的 JSON，也不改變任何驗證結果。
* 「完整」只表示每個指定的程式都已依這些規則讀取，不表示可編輯程式碼沒有其他途徑進入已批准程式（見下方限制）。
* 只讀已批准的內容：在暫存目錄（`/tmp/leanc-review-*`，結束後刪除）建立快照，只複製受保護檔；每個可編輯路徑（`sources.editable`、`lean.proofs`、`inductive.contracts`）放一個佔位檔，
  第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。Lean C 從不開啟或 stat 專案的可編輯檔，沙箱內的工具只看得到快照、系統目錄和工具自身所在的目錄，
  因此只要專案不在這些目錄之內，其內容、是否存在、類型和大小都不影響列表與執行時間。
  已批准程式若以 `#include` 包含可編輯檔（包括經由 `__has_include` 或包含搜尋順序），會在佔位檔上失敗，顯示為 `NOT READ`（includes the editable file ...）；
  內嵌組合語言中一般的組譯器 `.include` 也同樣失敗，但只是盡力而為：已批准程式中的內嵌組合語言仍可能不被審查發現地讀取檔案（`.incbin`、先以組譯器巨集重新定義 `.error` 再 `.include`），關卡則會拒絕這樣的驅動程式。
* harness 以 `cbmc --show-symbol-table` 讀取（harness 檔自身中的定義，包括暫定定義如 `int g;`，算作 harness 自己的定義，不列出；可編輯程式碼在另一位置定義該名稱時 cbmc 關卡為 `ERROR`），
  原生驅動程式以 `clang -c`（sanitizer 建置的選項）與 `nm` 讀取；只編譯與檢視，不執行專案的任何程式。函式庫名稱的分類與完整性關卡相同（`leanc/rules/c_symbols.py`），只是事實只來自已讀取的已批准程式。
* 不論 `spec.gates` 如何，inductive harness 以外的每個指定程式都會被讀取；`spec.gates` 中沒有關卡使用的程式（harness：cbmc；inductive harness：inductive；測試驅動程式：sanitizer；Lean 向量驅動程式：lean）為 `NOT READ` 時，原因會說明。
* inductive harness（`inductive.harness`）從不讀取：它永遠顯示為 `NOT READ`（工具欄為「not read by any tool」），不為它執行任何工具（`inductive.harness` 與 `verification.harness` 是同一個檔案時，該檔案只作為有界 harness 讀取一次），所以有 `inductive` 區段的 C spec 的列表永遠不完整；
  只有 inductive harness 從可編輯程式碼取得的名稱不會列出，批准者必須閱讀該 harness 的文字。`inductive` 關卡會在可編輯程式碼定義了 harness 翻譯單元也定義的函式或物件時、
  以及 harness 引入可編輯原始檔時以 `ERROR` 停止；harness 只是使用、而由可編輯程式碼定義的名稱沒有關卡會阻止（實測得到 `VERIFIED_INDUCTIVE`）。
* 寫入佔位檔之後，快照中每個受保護檔的 SHA-256 必須等於畫面顯示的雜湊，否則所有程式為 `NOT READ`。
* 無法讀取的程式（工具缺失、工具失敗、逾時、輸出無法解析、檔案缺失、包含可編輯檔）顯示為 `NOT READ` 並附原因，絕不顯示為空列表。
* 每個工具步驟最多 30 秒，整個讀取最多 120 秒（與 `verification.timeout_s` 無關）；未能及時讀取的程式為 `NOT READ`，預算在收集函式庫名稱時用完則所有程式為 `NOT READ`。工具啟動前在 stderr 輸出一行說明上限。
* `spec approve --yes` 不執行任何工具，只多輸出一行，指向 `leanc spec review`。C++ 規格不計算。
* 限制：只有可編輯程式碼自己使用的名稱不列出；`compile.flags` 中指定的連結器輸入（`-T` 連結器腳本、`-L` 和 `-l` 函式庫）不會被讀取：列出的名稱在原生程式中可能來自這樣的函式庫，
  連結器腳本也可以把驅動程式強定義的名稱綁定到另一個定義（C 規格在 Linux 上，有連結器腳本時 `sanitizer` 關卡與 Lean 測試向量不會通過）；明確 COMDAT 群組（組合語言 `.section` 加 `comdat`）中的驅動程式定義讀作強定義，不會列出，儘管同一群組中的可編輯定義可以取代它；
  沒有可用的沙箱（無 bwrap）時，已批准檔案若包含快照之外的路徑（例如指向專案的絕對路徑），會從那裡讀取，該檔案宣告的名稱算作函式庫名稱；函式庫名稱依 Lean C 固定的清單分類；
  Mach-O 目的檔的弱定義與 common 定義依同樣規則從 `nm -m` 文字讀取，未在 macOS 上測試；讀取期間若訊號終止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*`。
* 關卡的對應檢查：`cbmc`、`inductive`、`sanitizer` 與 Lean 測試向量只有在 harness 的前處理文字或驅動程式的目的檔於沒有可編輯檔的 `approved/` 目錄中仍然相同時才會通過，
  所以包含可編輯檔、或以內嵌組合語言讀取它的已批准程式得到 `ERROR`；harness 與可編輯程式碼共用的標頭檔定義在兩者中含義不同時，`cbmc` 關卡也不會通過。
* 驅動程式保有自己的定義：可編輯程式碼定義了原生驅動程式以弱符號或 common 符號定義的名稱時為 `SYMBOL_OVERRIDE`；C 規格在 Linux 上，`sanitizer` 關卡與 Lean 測試向量通過之前，
  以 GNU ld 的連結對映確認驅動程式目的檔的每個外部定義位於自己的區段與位移，且沒有連結器腳本參與（`-T` 選項、內容多於 `INPUT` 與 `GROUP` 的文字檔函式庫），否則為 `ERROR`。被 sanitizer 執行期或連結器自己取代的定義（弱定義的 `xdr_int`、`_end`）只列在 `details["driver_bindings"]`，不阻止通過；驅動程式若以名為 `_end` 的物件存放期望值，測試讀到的是 0。
* 關卡不會阻止其餘情形：已批准的 harness 或驅動程式只使用、而由可編輯程式碼定義的名稱作為對照時，專案仍可能在目標函式錯誤的情況下得到 `VERIFIED_BOUNDED`；批准前須由人判斷。可編輯程式碼經由型別轉換寫入已批准的 `const` 物件（未定義行為）也不會被關卡發現，除非測試執行到該寫入。

### 規格強度的證據：`leanc spec strength`

成功狀態只表示目前的程式碼通過已批准的測試、harness 與契約，不表示它們會擋下錯誤的程式。`leanc spec strength <spec>` 小幅改動已通過的可編輯 C 程式碼，
以同一套關卡逐一驗證每個改動程式（與修復迴圈相同的 `verify(candidate=...)`：先編譯與完整性關卡，再在沙箱中執行），並列出沒有被擋下的改動。

* 只是給審查者的證據：不改變任何判定、批准紀錄、帳本或專案檔案，也不寫 `run.json`（`leanc report latest` 不受影響）。
* 只有回報 `PASS` 的關卡才算「通過」該改動；`TIMEOUT`、`INCONCLUSIVE`、`ERROR` 與沒有執行的關卡照實列出。`inductive` 與 `wp` 的 `INCONCLUSIVE` 只表示沒有得到證明。
* 存活的改動不一定是錯誤的程式：可能行為相同，也可能是已批准的文字沒有規定該行為。沒有存活者不證明規格足夠強。
* 最佳化目的檔（clang `-O2`）與原程式相同的改動不判定；只差在未定義行為、而最佳化後相同的改動因此不會列出。
* 沒有任何改動版本得到判定的已編譯函式（由巨集或標頭檔寫成、寫法不被辨識、每個改動都被丟棄或拒絕，或執行提早停止）會逐一列出；一個可改動的函式都沒有時是錯誤（exit 2），不是「沒有存活者」。執行期間批准或受保護的檔案改變也以 exit 2 結束，不留下 `strength.json`。
* 需要已經通過的實作，所以在生成之後使用；修改規格、harness 或測試後，可在重新批准之前用 `--check-unapproved` 執行，它與 `verify --check-unapproved` 一樣會執行尚未批准的驅動程式與 harness。

## 驗證前檢查（每次 verify）

`check_approval` 在 **快照** 上檢查，任何一項失敗即 `SPEC_UNAPPROVED`：

* 有批准紀錄、`spec_id` 與 `version` 相符；
* 規格語意雜湊相符（規格被改 → 失效）；
* 受保護檔集合相同且每個檔案雜湊相符（harness/測試/標頭被改 → 失效）；
* 簽章金鑰存在、`key_id` 相符、HMAC 驗證通過（偽造或竄改紀錄 → 失效）。

## 為什麼修復代理無法「作弊」

| 作弊手法 | 防線 |
|---|---|
| 修改 harness / 測試 / 標頭 / 規格 / 批准紀錄 | 修復政策 `PATH_NOT_EDITABLE`（只允許 `sources.editable`、`lean.proofs` 與 `inductive.contracts`）；即使繞過，雜湊與簽章檢查也會使結果變成 `SPEC_UNAPPROVED` |
| 刪除失敗的 assert | harness 受保護；原始碼中 `assert(` 數量減少 → `ASSERT_REMOVED` |
| 在原始碼加 `__CPROVER_assume` / `LEANC_ASSUME` / `__builtin_assume` / `__builtin_unreachable` | `CPROVER_BUILTIN` / `ASSUMPTION_INJECTION` |
| 降低驗證強度（關閉 `--signed-overflow-check`、縮小 unwind、縮小輸入範圍） | 檢查類別、unwind、輸入限制都在已批准規格/harness 中；`MANDATORY_CHECKS` 不能被規格關閉；修復代理只能改原始碼 |
| 讓 harness 變成 vacuous（例如讓函式 `exit(0)` / `abort()` 或無窮迴圈） | 完整性關卡拒絕 `exit`/`_exit`/`abort`/`atexit`… 匯入（CBMC 把它們建模為 `assume(false)`，會悄悄刪掉輸入）；探針以 CBMC property 為單位計算，任何一個不可達 → `UNKNOWN`；無窮迴圈 → unwinding assertion 失敗 → `UNKNOWN`；都不算改善 |
| harness 以 `exit(1)`、`abort()`、受保護標頭檔中的 `require()` 或 `main()` 的非 0 傳回值回報錯誤，而 CBMC 不出聲地結束這些路徑（修正前任何錯誤都是 `VERIFIED_BOUNDED`；語料 `atk2/en1_check_that_exits` 到 `en3_require_of_the_header`） | 每一處都插入檢查：非 0 狀態是反例；指向這些函式的指標拒絕（`UNKNOWN`）。原生重放讀同樣的檢查，並把以訊號或非 0 狀態結束的執行當作矛盾 |
| harness 呼叫的是另一個函式，或另一個檔案裡與目標同名的 `static` 函式，或 `NDEBUG` 使測試驅動程式或 harness 的 `assert` 失效，報告卻寫著目標或測試通過（語料 `atk2/en5_harness_of_another_function`、`atk2/jc1_private_name_of_the_target`、`atk2/en6_tests_of_a_release_build`、`atk2/en9_config_header_of_a_release`） | 目標從未進入時 `UNKNOWN`；驅動程式以 `-UNDEBUG` 編譯；專案檔案自己定義 `NDEBUG` 而改變它們執行到的程式碼時 `UNKNOWN`（少的是直接寫在 harness 的 `main()` 裡的 `assert()` 時 `TOOL_ERROR`） |
| 覆寫 harness 依賴的符號（`__assert_fail` 讓所有 assert 消失、`nondet_*` 縮小輸入空間、`main`、libc 函式） | 完整性關卡：可編輯程式碼的外部定義必須是目標函式，或受保護標頭檔在檔案作用域以外部連結宣告的函式或物件；巨集、`static` 與 `static inline` 輔助函式、結構成員和參數都不算。它絕不能是函式庫名稱，目標函式也不例外（受信任的程式碼會依名稱呼叫函式庫函式：CBMC 的 `exp2` 模型呼叫 `pow`，`copysign` 模型呼叫 `fabs`，glibc 標頭在 harness 定義 `__OPTIMIZE__` 時提供的 inline `atof` 呼叫 `strtod`；名為這些名稱的目標函式會在 harness 的 oracle 內部執行。修正是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名並重新核准）：Lean C 的 C 函式庫清單、ISO C17 函式庫名稱、CBMC 5.95.1 有模型的函式及其模型內部定義並呼叫的 `pthread_mutex_cleanup`、`pthread_rwlock_cleanup`、harness、測試驅動程式或可編輯單元的系統標頭宣告的名稱（語言標準與 CBMC 的 gnu 模式）、clang 認得的 C 函式庫內建函式（在該單元中，以及不論 `compile.flags`，在 gnu 模式下對受保護標頭檔宣告的每個名稱），以及 glibc 2.39 標頭宣告或 `libc.so.6`、`libm.so.6`、`libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱的固定清單（`leanc/rules/glibc_names.py`；clang 與 gcc 在 `_GNU_SOURCE` 下的檢視，加上 clang 在 C11 之前的 X/Open 模式，再加上匯出檢視）。受保護標頭檔宣告的保留名稱永遠不是專案 API：可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`，但受保護標頭檔自己的巨集或 `static inline` 輔助函式仍可呼叫它；經由這種巨集或輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），以及只因受保護標頭檔宣告而成為專案 API 的匯入，在沒有其他可編輯檔案定義它時，必須由 spec 指定的每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義，即使 `gates` 不含建置該驅動程式的關卡（完整性關卡以 sanitizer 建置的編譯選項加 `-c` 編譯驅動程式並以 `nm` 讀取其外部定義），否則為 `DANGEROUS_IMPORT`，因為原生程式會從系統函式庫取得該名稱。保留名稱、`nondet_*`、`main` 和弱符號一律拒絕；`static` 函式也不得使用保留名稱、`nondet_*`、`main` 或 Lean C 的 C 函式庫清單中的名稱，不論定義怎樣書寫（名稱來自 clang AST，因為 CBMC 會忽略 `__popcnt` 等名稱的函式本體）；受保護標頭檔也不得給 `__builtin_popcount` 等編譯器內建函式寫函式本體（`TOOL_DIVERGENCE`）。信任規則：受保護標頭檔中的檔案作用域外部宣告允許可編輯程式碼定義並呼叫該名稱，除非 Lean C 把它辨識為函式庫名稱；沒有任何檔案包含的其他函式庫的函式（即使 `compile.flags` 以 `-l` 連結該函式庫）不會被辨識，不在固定標頭清單中的標頭與特性巨集之後的宣告（例如 `_REGEX_RE_COMP` 下的 `re_comp`、`re_exec`，兩者現在經由匯出檢視在清單中）也不掃描（實測：受保護標頭檔宣告 zlib 的 `crc32` 原型、harness 以它為 oracle、可編輯程式碼以與目標相同的錯誤定義它，結果為 `VERIFIED_BOUNDED`，main 亦同）。CBMC 關卡：若可編輯程式碼在不同檔案和行定義了驗證 harness 也定義的函式或物件，關卡為 `ERROR`，執行以 `TOOL_ERROR`（結束碼 30）結束，因為 CBMC 會默默只保留一個本體 |
| 讓不同工具看到不同程式（`#ifdef __clang__`、`__OPTIMIZE__`、`__CPROVER__`、`LEANC_VACUITY_CHECK`、`NDEBUG`） | 可編輯程式碼：完整性關卡拒絕在前處理指令中使用保留識別字/工具巨集。受保護標頭檔與 harness：`cbmc` 關卡逐記號比較 `clang -E` 與 `cbmc --preprocess` 中專案檔案的文字，差異若不能由 clang 編譯成相同的程式碼（`-O1`、不跑最佳化 pass、帶 sanitizer 檢測），關卡就不能通過（`UNKNOWN`，`project_text_differs`）；專案檔案的巨集若被之後進入的專案外標頭檔讀取，也要求相同的程式碼；`inductive` 關卡對它的 harness 做同樣的比較（`ERROR`）。`wp` 關卡在所有目標都已證明後比較 Frama-C 所證明的文字與使用 Frama-C 標頭檔的 `clang -E` 文字，並要求建置的文字走相同的專案行與專案巨集定義，函式庫的標頭檔與巨集不讀取專案（或 `compile.defines`）提供的名稱，clang 展開的註解與 Frama-C 解析到的註解相同（`ERROR`，語料 `atk2/w1`、`w3` 至 `w9`）。限制：不比較系統標頭檔與快照之外的檔案本身，只在工具檢測下引入的系統標頭檔看不到；IR 不顯示常數初始化式中的溢位與在所屬區塊之後使用的複合字面值；也不比較函式庫巨集在 Frama-C 自帶標頭檔與 glibc 中的值（`SOMAXCONN` 為 128 與 4096），以及函式庫整數型別的寬度與有無號（`clock_t` 為 32 位元無號與 64 位元有號）：索引取決於它們的程式仍可能為 `PROVED` |
| 用 CBMC 會無聲丟棄的字當名稱（欄位 `long __w64;`、`long _cdecl;`，或 harness 裡的 `typedef size_t __CPROVER_thread_local;`），讓 CBMC 分析的結構大小或輸入型別與 clang 編譯出的程式不同 | cbmc 關卡在 CBMC 分析任何東西之前，在每個單元（各可編輯原始檔與 harness，連同含入的標頭檔，含 vacuity 文字）的 `cbmc --preprocess` 輸出中按完整識別字尋找這 9 個字（讀字元而不是 C 語彙單元，不略過字串常值與指令行；只接受緊接在 `__attribute__((` 或 `__attribute((` 的 `((` 之後、或該清單中逗號之後當屬性名稱、在清單中之前只有名稱、數字、逗號、圓括號、`*`、`+`、`-` 和空白（空格、tab、換行）、且該 `__attribute__` 所在行之前沒有 `#` 的 `__aligned__`；已核准檔案中的三字元組或 `#pragma` 行裡的巨集會讓 clang 與 CBMC 讀到不同的文字（由程式文字比較拒絕），CBMC 對部分對齊要求的讀法也與 clang 不同（例如結構成員上參數是運算式的對齊屬性會被忽略），這些本規則都偵測不到）；命中 → `cbmc-silent-word` 診斷，`ERROR`（`TOOL_ERROR`） |
| 以巨集組出 `_Pragma(CPROVER check disable ...)` 關閉檢查、`#line`/linemarker 偽裝成系統標頭以隱藏分析器警告、`__VERIFIER_assume` | 完整性關卡（前處理後掃描 + 指令規則）；只涵蓋可編輯程式碼的文字。受保護標頭檔或 harness 中的 `#pragma CPROVER` 由 `inductive` 關卡的行標記檢查與 `cbmc` 關卡（下一列）拒絕 |
| 在受保護標頭檔或 harness 中寫 `#pragma CPROVER check push` 與 `#pragma CPROVER check disable "bounds"`，讓 CBMC 對其後的程式碼關閉檢查 | cbmc 關卡在任何 CBMC 執行前，在每個單元（各可編輯原始檔與 harness，含 vacuity 文字）的 `cbmc --preprocess` 輸出中尋找 `#pragma CPROVER`（含 CBMC 接受的空白寫法、行中位置、被忽略屬性內的引號之間；不略過字串常值）；命中 → `cprover-pragma` 診斷，`ERROR`（`TOOL_ERROR`） |
| 在 `compile.defines`、`compile.flags` 的 `-D`/`-I`、`sources.include_dirs` 或檔名中放入 shell 會解讀的字元，讓 `cbmc --preprocess` 執行的命令與規格所寫的不同 | `cbmc` 與 `inductive` 關卡在每次 `cbmc --preprocess` 之前檢查每個參數，只接受字母與數字（任何文字系統，含組合符號）、`_ @ % + = : , . / - ~` 和空格（`~` 與空格不能在開頭，tab 與換行不接受）；其他字元 → 不對該單元執行 CBMC，該關卡 `ERROR`（`TOOL_ERROR`；`cbmc` 關卡另有 `cbmc-shell-text` 診斷，`inductive` 關卡只寫在摘要中）。`(4 * 2)` 這類正常的值也會被拒絕 |
| 利用 CBMC 與 clang 對 struct/union 佈局的差異，讓 `sizeof`、`offsetof`、`_Alignof` 在兩邊不同（已測得：struct 內含 14 位元組陣列與 `unsigned int` 的 union、`unsigned char` 位元欄位、不帶參數的對齊屬性、`_Alignas(型別)`、空堆疊上的 `#pragma pack(pop)`、`-fpack-struct` 等 CBMC 不套用的旗標） | `cbmc` 關卡在 verify 之後逐一比對每個可編輯單元：clang 的除錯資訊（`llvm-dwarfdump`）與 `cbmc --show-symbol-table` 中，專案宣告的每個記錄的大小、成員位移、位元欄位位置必須相同；對齊以附加在兩邊前處理文字末尾的探針結構比較（專案在檔案作用域宣告的 struct/union/enum 標籤與完整物件型別的 typedef，以及名稱出現在專案文字中的系統記錄）。兩個工具對某個標籤各只有一個記錄時只按標籤配對（不看位置）；同一標籤有多個記錄（區塊作用域）時按定義所在的行配對，無名記錄按定義所在的行（該行上兩個工具各只有一個無名記錄，或各只有一個同種類、同成員名稱的無名記錄）、兩個工具都列出的 typedef 名稱或「是另一個記錄的按值成員」配對，其餘情況必須與 CBMC 中同種類、同成員名稱的每個無名記錄一致（CBMC 把成員相同的無名記錄合併為一個）；絕不以「第一個佈局相符者」配對，否則兩個互換的分歧佈局會互相抵銷。這種配對只有在除錯資訊列出單元定義的每個記錄時才可靠：clang 不為定義在運算式內（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、轉型、複合字面值）、參數列內或它不產生程式碼的函式（未被呼叫的 `static`/`inline` 函式）內的記錄寫除錯條目；記錄位於運算式或轉型內、或位於只在死碼中被呼叫（`if (0)`）的 `static` 函式內時，CBMC 會列出它（已測得），於是同標籤、或同一行上成員名稱相同的另一個記錄會被拿來代替它比較；因此另有一次 clang 編譯（選項相同，另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`）印出 clang 完成定義的每個記錄，該清單與第一次編譯的除錯資訊必須一對一列出相同的記錄。這兩個選項會改變 clang 的佈局（記錄在右大括號處就被佈局，寫在大括號之後的屬性尚未套用：尾置 `packed` 的 struct 由 5 位元組變為 8），所以清單出自獨立的編譯，只讀名稱、種類與行號，不讀大小。任何差異、佈局清單與除錯資訊不一致（定義在運算式內、參數列內或未被呼叫的 `static`/`inline` 函式內的 struct/union，系統標頭檔也算：包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的單元無法通過，包含 `<immintrin.h>` 的單元有無本步驟都是 `INCONCLUSIVE`；`-fblocks` 下的區塊指標型別同樣維持 `INCONCLUSIVE`）、列出記錄的那次編譯失敗（常數運算式依賴寫在右大括號之後的屬性：對尾置 `packed` 的 struct 寫 `_Static_assert(sizeof(...) == 5, ...)`）、單元文字寫出 clang 自己宣告的記錄標籤（`__va_list_tag`、`__NSConstantString_tag`：清單無法分辨程式以這種標籤定義的記錄）、只有一個工具列出的專案記錄、無法歸屬到單一 CBMC 記錄的記錄、探針無法拼寫的專案型別名稱（含 `$` 或非 ASCII 字母）或 CBMC 文字中沒有的專案型別名稱、除錯資訊中的 `_Atomic` struct/union/複數型別（clang 會填充，除錯資訊不記載填充後的大小）、不是 64 位元 x86-64 ELF 的目的檔（`-m32`、`-m16`：由 `llvm-dwarfdump` 印出的物件格式與位址大小判定，不看記錄清單，因為原始碼中的字串可以在清單裡多寫出條目）、無法安全讀取的除錯資訊都是 `ERROR`（`TOOL_ERROR`）。本步驟的限制：不比對 harness 單元；不比對對變數要求的對齊（物件的 `__alignof__`）；不比對在專案檔案中沒有檔案作用域名稱的型別（`va_list`、向量型別，以及只出現在運算式內、只被測量大小的物件中、或只作為宣告但未定義的函式回傳型別（`sizeof(mk())`）的 `_Atomic` struct 型別；大小與對齊由下一列核對）；區塊作用域記錄與沒有 typedef 名稱的無名記錄只比對大小與成員，不比對對齊；不比對被 `compile.flags` 項目改變大小、且沒有任何被比較的記錄或 typedef 帶有的型別（這樣的項目由下文的 `compile.flags` 檢查拒絕）；配對假設兩個工具讀到相同的宣告（受保護標頭檔讓 CBMC 在某個 clang 記錄的同一行多讀到一個無名記錄時，會拿它代替比較，已測得本步驟通過；程式文字比較會拒絕這樣的單元）；只比對大小、位移與對齊；`wp` 與 `lean` 關卡不做這項比對；只在 Linux x86-64 上測量過。這個步驟只會拿掉「通過」：佈局有問題而關卡原本會通過時為 `ERROR`（本步驟的工具執行逾時則為 `TIMEOUT`）；同一次執行中 CBMC 找到的反例照常回報，其他原因造成的 `INCONCLUSIVE` 維持不變，佈局問題記在 `details["record_layout_problem"]`（佈局有差異時，該反例是按 CBMC 的佈局算出的，與沒有本步驟時相同） |
| 寫出 WP 的模型與編譯結果不同的程式碼，讓錯誤的函式得到 `PROVED`（已重現：寫一個 union 成員再讀另一個、放不下的位元欄位值、`x + next(&x)` 這類求值順序未定的運算式、以 `char *` 或 `memset` 改寫 struct 中間的位元組、`int **` 轉成 `unsigned char **`、把全域變數的位址傳給讀寫同一全域變數的 helper、去掉 `volatile` 的指標轉換（也經由 typedef 或整數）、迴圈條件或步進中的 `continue`（Frama-C 當作外層迴圈的；`atk2/w56`）、從 struct 成員越入相鄰成員的寫入（`strcpy(r->tag, "ok")`、`char *end = &b->data[n]; *end = 0;`）、把 `int` 的位址交給寫入 `void *` 的函式、Frama-C 忽略的屬性、帶 `%n` 的非字面值格式、以非良基關係宣告的 `decreases`、以列舉常數為界的 `at < COUNT`（`at` 可為負，Frama-C 把常數當 `unsigned int`；語料 `atk2/w13_wp_enum_constant`）、由另一個常數算出而在 Frama-C 中值或正負號不同的列舉常數，與寫在 `enum` 一詞之前、只有 Frama-C 套用的 `packed`（`atk2/w21` 至 `atk2/w23`）、在函式或條件之內定義、與外層同名的 struct 或列舉常數（Frama-C 取用另一個定義或另一個值；`atk2/w25`、`w26`、`w28`）、受保護標頭檔中的屬性 `cleanup`；Frama-C 33.0 讀錯的寫法：兩個分支型別不同的 `x = c ? -1 : 0u`、設定過一部分又整個重設的陣列或 struct 初始值、沒有人使用其值的除法、運算或記憶體讀取（連同檢查一起被略去）、轉換為 typedef 或列舉的浮點值（沒有範圍檢查）、沒有先存入變數就轉換為整數的浮點運算結果（檢查的是捨入之前的值；條件運算式的分支也算）、寫在 `for behavior:` 之後的 `loop assigns`、`/*@*/`（其後的程式碼被略過）、放不進 `char` 的 `memset` 值、被捨入兩次的 `float`、轉換為 `double` 的 NaN、對 `\sign` 的契約、與 `\true` 或 `\false` 同在一個子句的 `^^`、承諾 NaN 的具名 behavior、只有一個界限的範圍、`\union` 的 `\subset`、右移後與 0 的比較、2^62 以上的浮點值轉為整數、輔助函式傳回的區域變數位址、契約透過指標讀取生命期已結束的區域變數或參數、傳給函式的二維陣列的一列、整個讀出或存入的二維陣列、經由去掉 `const` 的指標寫入常數區域變數或常數成員，以及 Frama-C 標頭檔中與 C 函式庫不符的契約；`atk2/w30_wp_conditional_converted_by_arm` 至 `atk2/w55`、`atk2/w60` 至 `atk2/w77`） | WP 以 `Typed+nocast` 模型執行，每個檔案作用域變數與函式內的 static 變數（沒有任何運算式取其位址的 static 純量除外），以及每個被取位址的區域變數與參數都放進記憶體，並在函式返回時改為未知值，所以轉換過的指標值未知，也不假設指標參數與全域變數分離；Lean C 編譯並載入 Frama-C 的一個模組（`leanc/data/wp/leanc_corrections.ml`），以精確的規則取代 WP 化簡器中三條錯誤的規則，並指出被整個讀出或存入的二維陣列與 Frama-C 語法樹中讀錯的標註；證明執行印出的任何警告，只要不在無害名單上（未知的類別或訊息也算）→ `INCONCLUSIVE`；WP 無法讀取的指標轉換也算：在標註中 WP 會丟掉那個子句，smoke test 就看不到矛盾；在程式碼中 WP 會漏掉被呼叫函式透過該指標的寫入；clang 語法樹中的位元欄位、求值順序衝突、去掉 `volatile` 的轉換、迴圈條件或步進中的 `continue`、可能移出 struct 成員的指標，以及 clang 指出的不會執行的初始值副作用 → `INCONCLUSIVE`；列舉只定義 `int` 常數時以 `-enums int` 執行 Frama-C，否則 clang 須在兩種常數型別下產生相同程式碼，不同 → `INCONCLUSIVE`；目標全部證明之後，Frama-C 還須確認專案寫到的每個檔案作用域列舉常數的值，以及列舉型別的大小與正負號，不同或沒有答案 → `ERROR`（逾時為 `TIMEOUT`）；不在檔案作用域定義的列舉或帶標籤的 struct、union（函式、參數列、條件、`sizeof`、型別轉換之內），以及兩個原始檔中常數相同而型別不同的列舉 → `INCONCLUSIVE`；受保護標頭檔中兩個前端讀法不同的字 → `INCONCLUSIVE`；上述 Frama-C 讀錯的寫法由 clang 語法樹、clang 的 `-Winitializer-overrides` 與 Frama-C 解析的標註文字找出，證明所依賴的 Frama-C 函式庫契約必須在接受的名單上：與 C 函式庫比較過，或對回傳值不作承諾（以 Frama-C 的屬性報告為準）→ `INCONCLUSIVE`，`/*@*/` → `ERROR`。失敗帶檔案與行號 |
| 利用沒有專案記錄帶有、而 CBMC 與 clang 算法不同的大小或對齊（`sizeof(va_list)` 為 8 與 24、向量型別的 `_Alignof`、對變數要求的對齊、只被測量的 `_Atomic` struct；語料 `gaps/l8_aligned_variable`、`gaps/l9_va_list_size`） | `cbmc` 關卡原本會通過時，最後核對每個可編輯單元與 harness 中專案檔案各行上的每個 `sizeof`、`_Alignof`、`__alignof__` 與 `offsetof`：clang 先從它自己的文字算出值（只當作提議），接著 clang 與 CBMC 都要接受各自文字的副本，其中每個運算式 X 換成 `(sizeof(enum { leanc_constant_i = sizeof(char[X == V ? 1 : -1]) }) * 0 + V)`；兩者都成功結束才算一致，因此讀錯一個值只會造成拒絕。不同、clang 算不出常數、或運算元範圍無法判讀時為 `ERROR`（`constant-agreement`），工具逾時為 `TIMEOUT`；沒有害處的用法也會被拒絕。限制：沒有以這些字詞寫出的大小（`va_list` 陣列兩個元素之間的距離仍為 `VERIFIED_BOUNDED`，所以上一列的佈局比對與記錄清單仍不可少）、系統標頭檔各行上的運算式、位於 CBMC 忽略之處的運算式（例如成員、typedef、變數的 `aligned(X)`與 `_Generic` 未選取的分支）、可編輯單元中下標為變數的 `offsetof`（列在 `details["constants"]`；其型別由上一列的佈局比對涵蓋，harness 沒有佈局比對，所以那裡是 `ERROR`）。`inductive` 關卡對其 harness 做同樣的核對（不同為 `ERROR`；語料 `atk2/s2_inductive_harness_size`）。`wp` 關卡對所證明的專案程式碼做同樣的核對：clang 的值來自建置的文字，Frama-C 要接受自己文字的副本，其中 X 換成 `(sizeof(char[X == V ? 1 : -1]) * 0 + V)`（列舉形式會被 Frama-C 在陣列邊界與列舉值中重複讀取而誤拒；語料 `atk2/w2_wp_va_list_index`） |
| 以 CBMC 收不到的 `compile.flags` 讓建置成為另一個程式（已測得 `VERIFIED_BOUNDED` 而建置結果不同：`-mfma` 融合乘加、`-ffast-math` 刪除 NaN 檢查、`-O2` 下受保護標頭檔檢測 `__OPTIMIZE__` 或使用 `__builtin_constant_p`、`-fshort-enums`、`-ffreestanding` 的 `uint_fast16_t`、`-T` 連結器腳本） | `cbmc` 關卡只在證明這些選項不改變所檢查的程式時通過：至多改變預先定義巨集的選項比較 `clang -E` 的專案程式碼行，影響出現在 clang 前端的選項比較未最佳化的 LLVM IR（兩邊文字只在程式碼上一致時，比較 CBMC 讀到的那一份），其餘一律 `INCONCLUSIVE`（清單見 [`compile.flags`](gate-integrity.zh-Hant.md#compileflags)）。後者只看規格就能判定，所以 `spec approve` / `spec review` 會警告，`inductive` 關卡在建置前停止，`run` / `repair` 不呼叫 provider。限制：harness 不以這些選項編譯；CBMC 不檢查的未定義行為在 `-O1` 以上仍可能讓建置結果不同（嚴格別名、`restrict`、錯誤的 `const`/`pure`/`nonnull` 屬性）；編譯器本身是受信任的：clang 18.1.3 在 `-O1` 以上把少數正確的程式譯錯，而 sanitizer 檢測與 `-fno-builtin` 常使這種錯誤消失，所以測試案例、Lean 測試向量與原生重放的輸入也以專案自己的建置執行（語料 `atk2/nb1` 至 `nb3`、`nb8`、`nb9`、`nb11`、`nb12`、`nb15`），其他輸入上的錯譯沒有關卡會發現（`gaps/nb6_places_beside_the_end_of_a_table`；inductive harness 中靜態儲存期物件的起始值也不在重放的輸入之內，`gaps/nb10_size_in_a_static_row`；太大而無法保存的輸入不會在專案自己的建置中再執行，`gaps/nb14_size_beside_a_large_page`）；`NDEBUG` 只從 CBMC 移除，它在專案文字中造成的差異由「讓不同工具看到不同程式」一列的比較發現 |
| 利用規則還沒有列出的 CBMC 與編譯後程式的差異 | 最後一道網，不是證明：`cbmc` 關卡通過之前，把 CBMC 為各程式碼區塊選出的輸入（先是 CBMC 另外尋找的、會把與指標共用位元組的 union 成員讀成位址的輸入）與它們的 512 個改動過的副本（一半由程式所做的比較選出）在沙箱內放到編譯後的程式中重放，斷言失敗或 ASan / UBSan 回報使關卡成為 `INCONCLUSIVE`。判定只看重放程式的結束碼，受測程式碼印出的內容、提早結束或崩潰都不能掩蓋其他輸入的結果，harness 自己定義的系統函式（例如 `clock_gettime` 的替身）也不會被重放本身呼叫（它直接使用系統呼叫）；重放只會讓結果變差。比較只用來選輸入，判定不讀它們。需要特殊值才出現的差異仍可能漏掉（例如由雜湊值、浮點數或多個同時成立的條件決定的），驗證範圍寫明有多少輸入與副本執行到底。之後反過來檢查：最多 16 次執行到底的輸入，連同直到 harness 結束時斷言中的數值與它的變數在探針處的數值，必須存在於 CBMC 的公式中（`native_paths`；逐個比較，不比較的數值見 `docs/status-semantics.md`），CBMC 只用編譯後的程式不會有的值才到達的 `LEANC_REACH` 也不算到達；兩者都不需要認得差異的原因，也只會讓結果變差。受測程式碼與重放在同一個行程，刻意偽造這些數字的程式碼可以使這兩項檢查看不到東西 |
| 讓結果取決於 C 未規定的求值順序（`table[count - w_trim(table, &count)]`；已測得 `VERIFIED_BOUNDED` 與 `VERIFIED_INDUCTIVE` 而編譯出的程式越界讀取，寫在可編輯程式碼、受保護標頭檔或 harness 中都行；改變自己所初始化物件的初始值，以及 CBMC 逐一存入成員而讀到新值的 `w = (struct window){.end = n, .back = w.end}` 也一樣；語料 `atk2/o1_order_editable`、`o2_order_header`、`o3_order_harness`、`o4_order_initializer`、`o5_order_struct_literal`、`o6_order_errno`、`o7_order_replaced_parameter`、`o8_order_literal_through_a_cast`、`o9_order_next_member`，位置只在某些執行中相遇的 `o10_order_count_in_the_data`、`o11_order_literal_over_its_operands`、`o12_order_second_byte_of_the_count`、`o13_order_two_lists_that_are_one`、`o14_order_inductive_count_in_the_data`、`o15_order_text_that_holds_the_length`、`o16_order_stepped_parameter`、`o17_order_inductive_stepped_parameter`、`o18_order_inductive_text_that_is_the_count`，`wp`：`w29_wp_order_of_a_replaced_parameter`） | `cbmc` 與 `inductive` 關卡在 clang 的語法樹上（各可編輯原始檔與該關卡的 harness）尋找這種運算式：沒有固定順序的兩部分中，一部分改變另一部分所讀取或改變的內容，初始值改變它所初始化的變數，或（只在這兩個關卡）賦值的結構字面值讀取可能已被取代的成員。被呼叫函式依其本體判斷，沒有本體的函式（`nondet_*` 與少數已知的函式庫函式除外）視為改變所有記憶體，透過參數所做的改變算在引數所指的整個物件上，兩個指標視為可能指向同一物件；形狀無法辨認時視為可能重疊。兩個位置都能在運算式之前重算時，這兩個關卡加入「兩者沒有共同位元組」的檢查（`leanc/rules/order_checks.py`），由 CBMC 對每次執行證明；其餘情形與檢查失敗時關卡為 `INCONCLUSIVE`，指出檔案與行號；讀不到語法樹時不會通過。與 `wp` 關卡共用同一條規則（`leanc/rules/evaluation_order.py`） |
| 在受保護標頭檔或 harness 中讓一個物件或函式有兩個名稱，或讓一個名稱代表兩個物件（已測得 `PROVED`、`VERIFIED_BOUNDED` 與 `VERIFIED_INDUCTIVE` 而編譯出的程式結果錯誤）：asm 標籤（也包括寫在 `sizeof` 或陣列長度裡的）、`internal_linkage` 屬性、`#pragma redefine_extname`、函式之外的組合語言、只有部分宣告帶有的 `section` 屬性（只影響 CBMC）；沒有定義的 weak 物件的位址（編譯出的程式中為 0，其他檔案的 `static` 同名物件不是它的定義）；glibc 為同一變數取的兩個名稱（`timezone` 與 `__timezone`）；連結器定義的名稱（`__start_<section>` 就是該區段的第一個物件）；harness 的假設以第二個名稱呼叫受檢查的函式（語料 `atk2/g3_renaming_pragma_header`、`g4_asm_label_in_a_block`、`g5_second_name_of_the_target`、`g6_section_after_a_function`、`g7_internal_linkage_header`、`g8_assembly_second_name`、`g9_renamed_library_function`、`g10_weak_name_in_harness`、`g11_second_name_in_glibc`、`g12_asm_label_in_sizeof`、`g13_weak_name_beside_a_static_object`、`g14_start_of_a_section`，`wp`：`w30_wp_asm_label`、`w31_wp_label_before_the_library`） | `cbmc`、`inductive` 與 `wp` 關卡在已有的 clang 語法樹上（不多執行工具）比較每個宣告的名稱與它的符號（`mangledName`），專案檔案中不相同的宣告使關卡為 `INCONCLUSIVE`，指出檔案、行號與名稱，反例仍優先；系統標頭檔自己的標籤不算。三個關卡共用同一條規則（`leanc/rules/symbol_names.py`）。可編輯程式碼中這些寫法已由完整性關卡拒絕。限制：受保護標頭檔中函式之內的組合語言（`wp` 的假設會列出它的位置，CBMC 忽略它的作用，不作任何回報）；harness 自己定義 `_end`、`_edata` 或 `__bss_start` 時，連結器仍以自己的位址取代該定義，這只有原生重放看得到（語料 `gaps/p1_end_value_in_a_branch`） |
| 利用 CBMC 把列舉運算元當作 `int`、clang 與 gcc 當作 `unsigned int`（沒有負的列舉常數時）的差異：`mode - 1 >= 0`、`(long)mode`、`table[mode - 1]`、列舉常數初始值中的 `(enum m)0 - 1 > 0`；或利用排在放不進 `int` 的列舉常數之後的常數在兩邊型別不同；或利用 CBMC 不依寬度提升位元欄位的指定值（`(s.level = x) - 3 < 0`）、以宣告型別計算 `s.level /= n`、把初始化 `_Bool` 位元欄位的值截成最低位元（`struct view v = {data, n, data};` 的 `present` 為假），以及只讀 union 初始值清單中的一個值；或把列舉型別定義在型別轉換之內，讓語法樹不顯示它；或利用 clang 把緊接在指定字元之後的字串存入該字元的陣列（語料 `gaps/l11_bit_field_assignment`、`atk2/x5_union_shares_braces`、`atk2/x6_bit_field_division`、`atk2/x8_enum_in_a_cast`、`atk2/x9_union_in_harness`、`atk2/x10_string_after_a_character`、`atk2/x11_bool_in_a_partly_filled_array`、`atk2/x12_enum_in_a_cast_with_a_pragma`） | `cbmc` 與 `inductive` 關卡讀取 clang 對每個單元文字的語法樹，只給 CBMC 轉換後的副本：在每個列舉運算元、這類常數的每次使用與位元欄位的每個指定值外加上明確轉換（語法樹沒有顯示的使用、CBMC 會存入別的值或漏掉溢位的位元欄位複合指定，定義在運算式或參數列之內的列舉型別與帶位元欄位的記錄，以及 clang 與 CBMC 填法不同的初始值則拒絕）；clang 對原文字與副本必須產生相同的未最佳化程式碼，且把列舉型別改為有號後程式碼仍相同（這也抓出語法樹不顯示的 `typeof`、`_Generic`、陣列大小與內建函式中的運算元）。`_Bool` 位元欄位的每個初始值同樣寫明轉換並以相同程式碼核對；會被截斷的複合指定（`v.seen \|= flags & 4`）則拒絕。做不到時關卡不能通過；反例照常回報 |
| 利用 CBMC 函式庫模型漏掉的結果或作用：`table[strcmp(a, b) + 1]`、`realloc(p, 0)` 傳回 `NULL` 後再次釋放、`putchar(300)` 傳回 44、`puts` 讀取沒有結尾的字串、`printf` 的 `%n` 寫入、以 `%d` 輸出 `double` 使 `%s` 讀到別的引數、失敗的 `malloc` 設定 `errno`、`sqrt(47558.0)`、比程式要求的更大的區塊（`malloc(n * (unsigned char)sizeof(char[260]))`）（語料 `gaps/o2_strcmp_magnitude`、`atk2/r1` 至 `atk2/r23`、`atk2/m1` 至 `atk2/m5`、`atk2/m7` 至 `atk2/m10`） | 兩個 CBMC 關卡都以 `leanc/data/runtime/library_models.c` 的模型回答這些呼叫；模型容許 C 函式庫與 CBMC 原模型的每個結果，並至少做 CBMC 原模型的檢查。沒有模型能回答的呼叫連同位置被拒絕（`INCONCLUSIVE`，反例仍優先）；審查結果見「函式庫模型」一節。限制：變大的區塊原地成長、釋放後的位址被重用、以 `char` 指標或指向第一個成員的指標讀取的填充位元組、沒有開啟過的 `FILE` 物件（語料 `gaps/o4_padding_bytes`、`gaps/o6_realloc_growth_by_pointer`；`gaps/o3_realloc_growth_in_place` 因位址當作數字使用而被拒絕，`gaps/o5_unopened_stream` 只在原生重放執行到時被拒絕） |
| 利用 CBMC 寫入位元組時漏掉的部分：`memcpy(copy, words, count * sizeof copy[0])` 後以最後一個字作索引，`memmove`、`memset` 與 harness 的 `__CPROVER_havoc_slice` 也一樣；從成員中間寫過成員邊界，一般指派、`++`、內建函式與位元欄位的寫入也一樣（`*(struct pair *)((char *)&m + 4) = p`；語料 `gaps/s1_store_across_members`、`atk2/xs1` 至 `atk2/xs11`；與複製的指標、`_Bool` 的位元組或 `const` 物件一起：`atk2/xj2` 至 `atk2/xj5`）；目的是兩個物件之一；迴圈契約的 `__CPROVER_object_upto(a, n * 4)`；目的是只有一個陣列成員的記錄、union 的陣列成員或堆積區塊（語料 `atk2/u1` 至 `atk2/u16`、`atk2/u19` 至 `atk2/u23`、`atk2/u26`、`atk2/m6`）；在長度執行時才知道的陣列或堆積區塊中只寫入位元欄位的一部分，寫入一個位元組也一樣（語料 `atk2/hb14_header_read_byte_by_byte`、`atk2/hb16_inductive_value_into_a_bit_field`） | 兩個 CBMC 關卡都以自己的模型寫入，inductive 關卡並取代 DFCC 對 assigns 範圍的 havoc；專案文字中的 `__CPROVER_array_copy`、`__CPROVER_array_replace`、`__CPROVER_array_set`，以及 inductive harness 中的 `__CPROVER_havoc_slice`，連同位置被拒絕（`INCONCLUSIVE`）。遺失位元組的一般指派取自 CBMC 方程式中的位元組寫入：`cbmc` 關卡以精確的寫入再驗證一次，`inductive` 關卡再建置一次，新的方程式中仍有遺失時不會通過；寫入堆積區塊中位元欄位的一部分時，`cbmc` 關卡一開始就使用由位元組組成的區塊；迴圈契約的 assigns 項涵蓋兩個成員各一部分時為 `INCONCLUSIVE`。限制：大小不是常數的寫入，目的是超過約 1000 位元組、元素大於一個位元組的陣列，或這種大小的物件中不是常數的位置，或程式同時有大小已知而元素大於一個位元組的堆積區塊時，求解器可能逾時或耗盡記憶體 |
| 利用 CBMC 計算時不回報的值：`__builtin_add_overflow` 等三個內建函式先把運算元轉換為結果型別（語料 `gaps/o1_overflow_result_type`）；NaN 或超出範圍的浮點值轉換為整數時得到某個數（`if (x < 0 \|\| x >= 4) return 0; return table[(int)x];`，語料 `atk2/y4_nan_index`）；每個物件只有一個完全對齊的位址，所以處理未對齊起點的程式碼永遠不會到達（語料 `atk2/y5_unaligned_start`）；經由沒有參數清單的宣告或指標呼叫函式時，把引數轉換為參數的型別（語料 `atk2/y7_old_definition_call`）；常數中位數過大的移位算出 0（`enum { SPAN = 1 << 32 }`，語料 `atk2/y6_constant_shift`）；union 中超過 64 個元素的陣列以 CBMC 已知的索引讀取時，得到一個任何寫入都不會改變的值（`message.bytes[0]` 在 `message.kind = kind` 之後，語料 `atk2/ua1_long_array_in_a_union` 至 `atk2/ua4_inductive_body_that_starts_in_the_header`）；任何長度的 union 陣列在 CBMC 已知的索引處更新時，後面的成員被改動兩次（`atk2/ua7_key_applied_twice`、`ua8`）；union 中同一位置有另一型別的指標，或程式以另一種指標型別讀取時，讀到最內層呼叫的指標（`atk2/ua9_name_of_an_inner_call`、`ua10` 至 `ua13`、`ua15` 至 `ua18`） | 同一步驟依 clang 的語法樹處理：結果型別放不下運算元所有值的呼叫、不在假設中而把位址當作數的轉換、看不到參數型別的帶引數呼叫都拒絕（`ERROR`，指明檔案與行）；可編輯單元與 harness 中每個浮點值到整數的轉換都加上範圍檢查，不符時是反例；位數過大或為負的移位由隱式 int 檢查的同一次 gcc 執行找出（`INCONCLUSIVE`）；union 含有陣列或指標時，兩個 CBMC 關卡把每個成員各放進另一個 union，CBMC 於是從整個 union 讀取（物件一開始內容不定，而且沒有函式能在自己的這種物件的位址還在使用時再次被呼叫時，指標保留名稱；由讀取每個指標的第二次執行判定）；CBMC 的符號表中若仍有會讀錯的 union，拒絕（`ERROR`）。限制：透過 union 或 `memcpy` 讀取的位址與 NaN 的位元（語料 `gaps/f1_nan_bits`）、字串常值之間的 `==` 都未偵測 |
| 利用 CBMC 的指標與變數模型：`goto` 或 `case` 跳過宣告後，變數仍有宣告給的值（語料 `atk2/j1_goto_past_declaration`、`j2_case_past_declaration`、`j7_goto_into_a_for_loop`）；一個物件的結尾永遠不等於另一個物件的開頭（`j3_end_of_another_object`）；超出偏移位元的索引回到陣列開頭（`j5_index_beyond_the_offset_bits`）；只由條件決定物件的指標，寫入會消失（`j4_pointer_chosen_by_an_assumption`、`j6_pointer_set_on_one_path`、`j8_address_in_an_integer`、`j10_pointer_of_an_assumption`、`j11_copy_to_a_pointer_of_an_assumption`、`u17_row_that_an_assumption_chooses`、`u18_grown_list_with_an_unset_item`、`u24_copy_to_a_pointer_that_memcmp_chooses`、`u25_store_to_a_pointer_that_memcmp_assumes`；迴圈合約讓指標變成任意值時 `VERIFIED_INDUCTIVE` 也受影響，`j9_object_of_a_later_turn`） | 跳過宣告且之後使用該變數的跳躍拒絕（`ERROR`）；指標比較與陣列元素的位址加上明確的運算，讓 CBMC 探索兩種結果並檢查範圍；verify 執行以 `--show-points-to-sets` 列出每次存取所知的物件，不知道物件時為 `INCONCLUSIVE`（`details.unknown_pointers`）。程式中任何兩個指標的比較或 `__CPROVER_` 判斷都算條件（`atk2/j43_cell_that_a_branch_chooses`、`ctl/j44_cell_that_a_call_finds`）。未偵測：假設中兩個指標相等或不等 |
| 讓第二次驗證接受遺失的寫入：以 `double` 複製指標（語料 `atk2/j14_pointer_in_a_double`）、以 `memcmp` 按位元組比較後才使用（`j15_pointer_compared_by_its_bytes`）、集合中另有同一物件的另一個元素（`j16_element_in_a_double`、`j23_element_behind_a_null_check`）、在假設中寫入（`j24_table_written_in_an_assumption`）、由整數做成指標（`j25_number_as_a_pointer`）、把陳述式運算式的指標交給內建函式（`j26_result_through_statements`）、逐位元組複製、使集合指出同一物件的錯誤元素（`j29_element_copied_byte_by_byte`、`j30_mark_copied_byte_by_byte`）、空指標檢查之後由假設選定的指標（`j17_open_pointer_behind_a_null_check`）、以 `memcpy` 把含有指標的記錄放進表格中位置未知的一格，使之後的寫入落在舊的元素（`ja1` 至 `ja4`）、由不屬於任何記錄的連結走回記錄（`container_of`）而寫壞半個連結（`ja6_half_a_link_through_a_member`）、只清掉連結或文字指標的一半，而在 CBMC 的編碼中仍是同一個物件（`ml2_letters_wiped_over_a_link`、`ml3_half_of_a_text_pointer_printed`、`ml6_letters_wiped_step_by_step` 至 `ml9_letters_wiped_beside_a_kept_number`，由參數列之後的記錄讀回的 `jn1_half_of_a_link_through_an_argument`，`jn6_half_of_a_link_beside_a_flag` 至 `jn10_share_over_half_of_a_link`，以及函式從單一成員的位址多寫一個數字的 `jf5_age_stored_as_a_list_of_numbers`，以及只在核准的迴圈界限下才看得出有指標不知道物件的 `ja8_half_a_link_of_a_tree`） | 兩個關卡的第二次執行都在每次經由指標的存取之前（以及把指標交給函式庫函式之前），證明 CBMC 知道該指標的物件：經由兩個值相同的新指標讀到同一個位元組；不知道物件時兩者各自讀到任意值，該檢查失敗，不會通過。把指標當作別的東西處理的程式（型別轉換、union、`memcpy`、`memcmp`、由整數做成；`leanc/rules/pointer_bytes.py` 看整個程式的語法樹）一律做第二次執行，在每次存取處把任意位元組寫入後再經由不帶位移的指標讀回，證明 CBMC 用的位移就是指標的位移；證明不了時再執行一次，不用集合中的位移，由指標本身決定位置（語料 `atk2/j35_element_copied_byte_by_byte` 至 `j38_leaf_behind_a_tag`、`ctl/j39_queue_sorted_by_bytes`、`ctl/j40_cell_of_a_union_copied_as_a_number`；型別逐項比較：`atk2/j51_second_row_of_a_table`、`j52_item_with_two_meanings`、`j53_slots_read_as_numbers`、`j56_mark_behind_a_countdown`；以位元組保存指標的容器：`ctl/j57_vector_of_names`、`j58_queue_of_jobs`、`j59_heap_of_timers`、`j60_list_of_names`；`strtol` 經由這種指標讀取字串並寫入結尾：`atk2/xb2_end_kept_for_the_other_text`、`ctl/xb1x_lower_number_of_two_texts`），比較與相減的指標一律不用集合中的位移，因為 CBMC 在分支上也依集合判斷 `p == &x`（`atk2/j45_tag_behind_the_first`、`atk2/j46_log_that_an_assumption_keeps`、`ctl/j47_tag_before_a_kept_place`）。寫入指標的 `memcpy`、`memmove`、`memset` 必須寫入整個指標，由插入的檢查證明（`atk2/j49_route_with_half_a_pointer`、`j50_log_closed_by_the_size_of_a_number`；同名而不同大小的結構：`jx1_job_cleared_by_another_struct_of_its_name`；與結構同名的 enum，以及長度是數字而檔案中有兩個同名結構：`jy2_entry_cleared_by_an_enum_of_its_name`、`jy3_half_a_name_beside_another_entry`；沒有名稱的結構：`jy5_half_a_name_in_a_struct_without_a_name`；整個陣列的位址：`jz2_entries_cleared_by_an_enum_of_their_name`、`jz3_table_cleared_into_its_first_name`；結構中的結構：`jz5_entry_with_a_label_beside_another_entry`；以同名的數字覆寫：`jz6_number_of_the_name_copied_over_a_name`；由另一筆記錄的中間複製：`jz9_name_written_from_inside_another_entry`；由數字或位元組複製：`jz10_number_written_over_a_name`、`jz11_bytes_written_into_a_name`；記錄之後的資料不檢查：`ctl/jz4x_text_behind_its_record`）；其他只寫入指標一部分的寫入（位元組數寫錯的迴圈、另一個檔案中的複製函式、經由型別轉換存入並在指標中間結束的結構、在結構內以位元組計算的位址、把數字或位元組複製到 `p + 1`、經由 4 位元組以下的型別或 union 成員）由最後一次執行判斷：只有程式文字不能排除這種寫入（`leanc/rules/cut_pointers.py`）、而關卡原本會通過時，才在程式文字中記下每次寫入，並讓 CBMC 為任意一個 8 位元組的位置證明，只寫入一部分之後沒有人把它當作指標讀取（`leanc/rules/pointer_parts.py`、`leanc/data/runtime/pointer_parts.c`；讀到時為 `INCONCLUSIVE` 並指出行號；語料 `gaps/ja8_half_a_link_within_the_last_round`、`gaps/jz8_half_a_name_from_inside_the_entry`、`gaps/xj1_low_half_of_a_pointer_stored`，先前皆為 `VERIFIED_BOUNDED`，以及 `atk2/pp1` 至 `pp8`；沒有人讀取的部分、有標記的 union、完整的逐位元組複製照常通過：`ctl/pp1x` 至 `pp6x`）；未偵測：由計算出的、或由呼叫以數的形式傳遞的兩半拼成的指標，以及 `inductive` 關卡自己的 harness。無法在每次存取前加上檢查的程式不做第二次執行。`inductive` 關卡另以同一份存取清單判斷，並在迴圈之前檢查契約所經由的指標的位移（`atk2/j41_contract_of_another_log`）；該檢查對沒有任何執行到達的一輪（串列最後一筆之後）自然成立，所以走訪串列與樹的正確程式可以通過；但它看不出只寫了一部分的指標，因此只有在程式的每次寫入都屬於已知會留在原處、或由同一次執行的檢查擋住的形式時才接受（`leanc/rules/cut_pointers.py`；形式列在 `known_forms.py`，指標為哪個位置而做由 `loose_pointers.py` 看 harness 的 `main()` 能到達的全部程式碼；原有依型別的問題仍然保留，其中單一成員的位址由 `still_pointers.py` 逐一追蹤經過的變數、參數與結果，只在原處讀寫的不算離開；表上沒有的形式、找不到來源的指標，在運算式中定義而語法樹不顯示的具名型別（`atk2/jx2_runs_behind_a_struct_in_a_cast`），以及在同一個檔案中既是結構又是另一個型別的名稱（`atk2/jy1_mark_cleared_by_a_struct_of_its_name`、`jy6_mark_and_struct_of_one_function`；另一個檔案中的同名 enum 視為不同的型別：`jy4_mark_of_another_file`）一律視為可能切斷指標，語料 `atk2/jw1_first_part_cleared_too_far` 至 `jw17_two_unnamed_views`；拒絕時指出原因，`details.links_may_be_cut`），否則集合中只剩數字與物件的指標仍被拒絕 |
| 利用 CBMC 5.95.1 仍有、上游後來才修正或至今未修正的錯誤：次正規數的商捨入錯誤（語料 `atk2/k1_subnormal_quotient`）；`goto` 離開區塊、沒有大括號的分支結束或陳述式結束之後，變數、複合字面值與傳回的結構仍然存活（`k2_goto_out_of_a_block`、`k9_goto_out_of_a_block_inductive`、`k11_goto_back_to_an_else`、`k3_literal_in_an_if_header`、`k4_returned_array`）；`goto` 往回越過宣告之後讀到另一輪的變數（`k10_goto_back_over_a_declaration`）；`do` 迴圈中跳出迴圈的 `goto` 或 `return` 在某一輪必然發生時，先前由迴圈條件離開的執行路徑全部遺失（`a1_retry_left_by_a_goto`、`a2_wait_left_by_a_return_header`、`a3_draw_left_by_a_return_harness`）；迴圈條件或步進中的 `break` 或 `continue` 被當作外層迴圈的（`a5_break_in_a_condition`）；寫入字串常值或 `const` 物件不回報（`k5_string_write`、`k12_literal_in_a_call_that_is_read`、`k13_literal_without_its_const`、`k14_inductive_literal_write`、`k17_settings_behind_a_cast` 至 `k20_table_of_another_file`）；標頭檔或 harness 的組合語言敘述被略去（`m30_byte_order_in_assembly`、`m31_counter_in_a_harness_helper`）；一個檔案私有的名稱（`static`、`typedef`）讓其他檔案共用的物件分開（`k6_static_name_of_a_shared_object`、`lk1_type_named_as_an_input_of_the_harness` 至 `lk4_type_of_the_harness_named_as_a_shared_object`）；原型的型別與定義不同，或定義為 `const` 的物件在另一個檔案宣告成可寫入（`lk5_bool_prototype_of_a_char_function` 至 `lk9_const_object_written_elsewhere_inductive`）；以 `float` 呼叫舊式定義，或宣告漏寫呼叫方式屬性或以值傳遞的結構的對齊（`lk10_float_parameter_of_an_old_style_definition` 至 `lk12_alignment_of_a_record_left_out`）；經由指標寫到成員陣列的下一列或下一個成員時寫入遺失（`k7_row_behind_a_row`、`k8_guard_behind_a_buffer_harness`、`k16_header_of_a_frame`） | 除法加上檢查，不成立時 `UNKNOWN`；經由指標的寫入加上檢查，寫到字串常值或 `const` 物件時為反例；會被執行到的組合語言敘述為 `UNKNOWN`；離開區塊與往回的 `goto` 改寫成先離開、再進入的兩步，分支加上大括號，`do` 迴圈加上通往出口的跳躍，存取成員陣列的指標先算出位址，之後 CBMC 得到與建置相同的結果；保留的指標、計算的 `goto`、迴圈條件或步進中的跳躍、型別不相容的宣告則拒絕（`ERROR`）；漏寫呼叫方式屬性為 `UNKNOWN`；含私有名稱的檔案較晚連結，沒有合適的順序時也拒絕。`tests/fixtures/release_defects/defects.json` 列出這些錯誤與對應的小程式：評估新的 CBMC 版本時，`tests/test_release_defects.py` 指出哪些錯誤已不存在；`answer` 為 `null` 的錯誤 Lean C 沒有處理。限制：寫入自動儲存期的 `const` 物件、自行改變的 `volatile` 物件都未偵測 |
| 利用 CBMC 改用任意值之處：harness 的假設只靠這種值成立，沒有任何執行能通過，探針卻被回報為到達（語料 `atk2/sv1_cell_that_is_never_alive`、`atk2/sv4_sensor_that_weighs_too_much`；`atk2/sv8_cell_alive_behind_the_claim` 只在 vacuity 執行中出現）；兩個已知的 `float` 相除，商低一個單位（`atk2/sv5_litres_one_step_too_low`）；`x /= f(&x)` 的除數改變被除數（`atk2/sv7_share_of_a_tank_that_rises`）；以 CBMC 錯誤的 `fmod` 模型隱藏表格外的索引（`atk2/sv6_heading_through_fmod`）；把放不進位元欄位寬度的浮點值存入它（`atk2/sv9_pixel_of_a_full_share`，C 未定義，gcc 與 clang 的結果不同） | 兩個關卡都讀取 CBMC 的 `warning: ignoring` 訊息，有任意值就沒有結論；位元欄位與浮點數之間的轉換明確寫出並依寬度檢查（`ctl/sv4x_weight_of_a_sensor`），已知的商以更寬的型別計算（`ctl/sv5x_litres_of_two_constants`），就地相除時先算除數、後讀被除數，與 clang、gcc 相同（`ctl/sv7x_share_of_a_tank_that_rises`），`fmod` 的模型未經測量，呼叫它時沒有結論。限制：浮點值轉換為列舉型別仍被拒絕；未知的訊息格式一律視為任意值 |
| 利用 CBMC 的可變引數：參數清單之後的引數沒有 C 的預設提升，`va_arg` 只檢查型別不大於引數，所以 `va_arg(list, float)` 讀到正確的數（語料 `atk2/va1_mean_of_floats_read_as_float`）、`double` 的結束標記讀成 `int`（`atk2/va3_end_mark_of_another_type`）、`long` 讀成 `double`（`atk2/va4_total_read_as_a_rate`）；`va_list` 以值傳遞，交給函式後再讀又從頭開始（`atk2/va2_marks_counted_in_a_used_up_list`），以兩個名稱交出時也一樣（`atk2/va6_first_copied_too_late`）；清單從 `va_start` 所寫的參數之後開始，編譯結果則從最後一個參數之後（`atk2/va5_list_started_at_the_count`） | 引數以 C 的提升傳入，含有浮點數的引數另加記號，每個 `va_arg` 斷言引數以該型別傳入，不符時是反例；交給可能讀取它的函式之後再次使用，或在函式持有期間以另一個名稱改變的 `va_list` 沒有結論，補救是 `va_copy()`；`va_start` 改寫為最後一個參數；同名而參數清單不同的兩個函式型別拒絕（`atk2/va7_two_readers_of_one_name`）（`leanc/rules/variable_arguments.py`、`argument_lists.py`；正確的寫法：`ctl/va1x_mean_of_measurements`、`ctl/va2x_line_measured_before_it_is_read`、`ctl/va3x_lower_of_two_measurements`）。限制：清單在函式持有期間以另一個名稱覆寫、又再交給另一個函式時不回報（C17 未定義）；大小相同且以相同暫存器傳遞的另一型別不回報（`long` 讀成指標、一個不含浮點數的 struct 讀成另一個，包括它的填充位元組） |
| 利用 CBMC 給條件運算式的型別：`c ? 陣列 : NULL` 是 `void *`，`+ 1` 只移動一個位元組，所以以位元組計算的位置看來正確（語料 `atk2/da1_place_counted_in_bytes`）；`c ? 陣列 : 0` 使 CBMC 停止；兩個分支的指標型別不同、逗號之後或 `__builtin_choose_expr` 中的陣列也讀成另一種型別 | 在其他規則讀取檔案之前，把 C 對這種陣列與分支隱含的指標轉換明確寫出；clang 的中間碼證明編譯結果不變（`leanc/rules/decayed_arrays.py`；正確的寫法：`ctl/da1x_place_in_a_table_or_nothing`） |
| 利用 CBMC 以兩個名稱記錄同一個陣列變數：指標在一條路徑上指向整個陣列（`&rates`），在其他路徑上指向元素的成員，讀寫就落在錯的元素（語料 `atk2/am1_table_by_two_names`、`atk2/am2_table_by_two_names_in_a_loop`；陣列字面值與字串：`atk2/am7_literal_by_two_names`、`atk2/am11_text_by_two_names`） | 在其他規則讀取檔案之前，把陣列變數、陣列字面值與字串的 `&rates` 寫成由第一個元素轉換而來的指標（`leanc/rules/decayed_arrays.py`）；仍以兩個名稱出現的陣列由 CBMC 列出的指標集合認出，沒有結論（正確的寫法：`ctl/am1x_table_by_two_names`、`ctl/am2x_table_by_two_names_in_a_loop`） |
| 利用 CBMC 的內建函式：`__atomic_exchange` 的結果寫到新值所在之處時，目標得到舊值（語料 `atk2/am3_exchange_into_its_value`）；`float` 的 `__atomic_compare_exchange` 比較數值而非位元組（`atk2/am4_exchange_finds_a_negative_zero`）；溢位與原子內建函式把結果存到成員陣列之後（`atk2/am5_product_behind_the_slots`、`atk2/am6_value_loaded_behind_the_slots`、`atk2/am10_exchange_behind_a_kept_slot`） | 交換的舊值先存在暫存變數、最後才寫到結果的位置，新值以位元組複製（`atk2/am9_exchange_copies_the_bytes`）；浮點數以同寬的無號整數比較；有號的原子加減以無號型別計算，規格要求 `conversion` 或 `unsigned-overflow` 檢查時除外（`leanc/rules/atomic_built_ins.py`）；每個讀寫的指標都以它所指名的陣列檢查（正確的寫法：`ctl/am3x_exchanged_and_counted`、`ctl/am5x_results_in_the_slots`、`ctl/am9x_exchange_beside_a_name`、`ctl/am12x_exchange_of_a_literal`） |
| 利用 CBMC 檢查類別漏掉的錯誤：成員陣列之前的索引（`table.cell[-1]`，CBMC 的下界檢查只看整個物件）、由 0 往下迴繞的 `size_t` 索引（`own[n - 1]`）、經指標超出成員陣列（struct 的最後一個陣列也一樣，除非長度為 `[]`、`[0]` 或 `[1]`；語料 `atk2/jn4`；沒有標籤的 enum 的陣列：`atk2/jz1`；名稱在同一個檔案中有兩種意義的元素拒絕：`atk2/jz7`）、向量之外的索引（`atk2/jn5`）、二維陣列一列之外的行、`strcpy(p->nick, name)` 或 `memset(at, 0, 8)` 寫進同一 struct 的下一個成員、`strlen(p->code)` 讀過成員的末端，也在得到 `p->nick` 或傳回它的函式中，以及那裡的 `*to++ = c`、`item->price`，還有表格最後一列或最後一個 struct 之後的 `strcpy(names[n], name)`，以及經由存在記憶體中的指標或函式指標的函式庫呼叫（`strcat(cursor->at, name)`）（語料 `atk2/m12` 至 `atk2/m48`；由 struct 或一列的位址，或以 `offsetof` 做出的字元指標，或長度為 `[]`、`[0]`、`[1]` 而後面還有其他資料的最後一個陣列，可能到達 `strcat`、`strncat` 時沒有結論：`ERROR`）、除以 `-0.0`、只有 `default` 的 `switch` 的運算式、`return (void)t[i];`、以 union、指標或 `memcpy` 寫入 2 的 `_Bool`（語料 `atk2/z21_flag_in_a_message` 至 `atk2/z24_flag_of_a_union_in_another_file`）、無號數的 `-x`（`unsigned-overflow` 的檢查方向相反）、位元欄位與列舉型別的截斷、0 乘以無限大、經由另一個型別的函式指標呼叫函式（語料 `atk2/z1_index_before_a_member` 至 `atk2/z20_entry_at_not_found`） | 同一步驟在 CBMC 讀取的文字中依 clang 的語法樹加入檢查或明確的轉換，強制類別不需要規格要求，其他類別只在規格要求時加入；加不進去的寫法拒絕。`tests/test_cbmc_check_agreement.py` 對每個運算子、型別與上下文逐一比對 clang 的 sanitizer 與 CBMC，漏掉任何一個就失敗。`inductive` 關卡讀取只有強制類別檢查的副本。`wp` 關卡在 Frama-C 的執行期守衛不產生目標時（無號數的 `-x`、負值轉換為較寬的無號型別、列舉型別的轉換，以及 Frama-C 丟棄的未使用運算式，語料 `atk2/w30_wp_dropped_division`、`atk2/w31_wp_enum_as_a_byte`）不通過，而且同樣理會 `contract.safety` 要求的類別。限制見規格格式的「CBMC 檢查類別」 |
| 利用 CBMC 讀到程式碼時還不知道長度的陣列：標頭檔宣告 `extern uint32_t slots[];`，其下的內聯函式寫入或越過末端讀取，表格在更下面才定義（語料 `atk2/le1`、`atk2/le2`、`atk2/le6`）；沒有受檢查的檔案定義的表格，一條路徑上的比較或寫入對所有路徑成立（`atk2/le3`）；只在可編輯檔案中宣告的、比實際更長的長度（`atk2/le8`），也包括 harness 宣告了另一個長度而沒有使用該表格（`atk2/le9`、`atk2/le10`）、只由可編輯檔案寫出的 struct（`atk2/le11`），以及連結器會換成 driver 表格的 common 定義（`atk2/le12`）；harness 中長度為 `const long` 的可變長度陣列，條件一固定長度，寫入與讀取就不再相遇（`atk2/le4`、`atk2/le7`）；長度是 `static const long` 變數的二維陣列；初始值被丟掉的最後一個成員（`{7, "ok"}`，`atk2/le5`）；由浮點數的商算出的長度（`atk2/rj1`、`atk2/rj2`） | 運算元步驟把 clang 在檔案結尾知道的長度寫入每個空的方括號，其他檔案給出的長度也一樣，再讀一次文字並證明只有長度改變；同一陣列在各檔案中的長度逐一比較；可變長度由 CBMC 自己的變數保存，並檢查它是正數；常數變數的長度與太晚設定的數改寫成數字。不能改寫的寫法使關卡為 `UNKNOWN`，不執行 CBMC。剩餘：harness 中以指標指向可變長度的列等型別一律拒絕，不是檢查 |
| 利用 CBMC 前端存到別處的值與取自別處的型別：沒有自己大括號的長陣列，每個元素都得到第一個值（語料 `atk2/fr1_first_value_of_a_long_array`）；與 `n--` 寫在同一個宣告中的可變長度陣列，長度取自改變之前（`atk2/fr2_length_taken_too_early`，寫在 harness）；函式內的 `struct s;` 與參數列中的定義，之後仍取到外面同名的型別（`atk2/fr3_type_declared_again_in_a_block`、`atk2/fr4_type_of_a_parameter_list`；寫在屬性之後的標記：`atk2/fr9_type_behind_an_attribute`）；`if` 的條件中定義的型別，之後仍取代外面同名的型別（`atk2/fr8_type_kept_behind_a_condition`），或因插入的檢查而太早結束（`atk2/fr11_type_inside_an_inserted_check`）；屬性中的大括號使運算式中的位元欄位不被看見（`atk2/fr10_bits_behind_an_attribute`）；`(int){n} = 5` 改變 `n`（`atk2/fr5_store_in_a_literal`）；取代一部分的值存進索引或引數（`atk2/fr6_value_replaced_in_part`）；以無名位元欄位開頭的 union（`atk2/fr7_union_behind_a_hole`，寫在標頭檔）。同樣的寫法也讓正確的程式得到反例 | 運算元步驟把共用的宣告拆開，讓陣列有自己的陳述句；其他寫法依 clang 的語法樹拒絕，關卡為 `UNKNOWN`，不執行 CBMC（`leanc/rules/initialisers.py`、`variable_arrays.py`、`reused_tags.py`、`folded_literals.py`；正確的寫法：`ctl/fr1x_values_of_a_ring`、`ctl/fr2x_list_beside_two_numbers`、`ctl/fr3x_types_of_inner_blocks`、`ctl/fr5x_literals_with_an_address`、`ctl/fr8x_types_and_lists_that_stay`）。Frama-C 讀這些寫法時與 clang 相同，或拒絕它們，或由 `wp` 關卡的模型缺口攔下 |
| 利用 CBMC 5.95.1 處理呼叫與生命週期的錯誤：只有一個函式的常數函式表（缺少的項目、超出表格的索引、索引中的空指標與除以零都不檢查；語料 `atk2/ca1_kind_of_a_missing_message`、`ca4_kind_of_a_missing_message_inductive`），或其中一項指向非常數物件的表格（執行另一個函式，`ca6_speed_of_a_second_driver`）；返回之後仍指向參數的指標（`ca2_window_of_a_rare_kind`、`ca5_window_of_a_rare_kind_inductive`）；區塊結束之後重複同一個存取（`ca3_text_read_again_behind_its_block`）；會呼叫自己的函式中，被跳躍略過宣告的變數得到另一條路徑的值（`ca7_score_behind_two_jumps`、`ca8_score_behind_a_case`） | 兩個關卡：呼叫的指標先讀入變數；取得參數位址的函式使用一份會結束的複本；指標可能指向內層區塊的物件時，各次執行傳入 `--retain-trivial-checks`（inductive 關卡一律傳入）；這種變數宣告在所在區塊的開頭。都是反例或未證明的性質，無法移動宣告時拒絕 |
| 在建構子中 `atexit(_exit(0))` 偽造測試結果 / 躲過 LSan | 拒絕 `.init_array`/`.ctors` 與 `atexit`/`_exit` 匯入；未通過則不執行測試 |
| 測試程式在執行中竄改快照中的 harness | 沙箱只給測試程式自己的目錄（唯讀）與空白案例目錄；批准在每個形式化關卡（cbmc、inductive、wp、lean）前與結束時於快照上再檢查 |
| 把批准紀錄回滾到被取代的舊版本 | `$LEANC_HOME` 中的簽章帳本記錄每個專案+規格已批准的最高版本 |
| 吞掉錯誤 / 固定回傳值 | harness 的後置條件 assert（例如 `*out == arr[idx]`）+ `TRIVIALIZED_TARGET` 啟發式 |
| 關閉警告 / sanitizer | `WARNING_SUPPRESSION`（`#pragma clang diagnostic`）、`SANITIZER_SUPPRESSION`（`no_sanitize`） |
| 嘗試存取主機 / 網路 | `DANGEROUS_CALL`（system/popen/exec/fork/socket/...）+ 沙箱（無網路、唯讀系統目錄、uid nobody） |
| `#include "/etc/shadow"` 洩漏資料 | `INCLUDE_ESCAPE`；沙箱啟用時（`sandbox: none` 會連同工具一起關閉）編譯器/CBMC 也在沙箱中執行，除唯讀的系統目錄（`/usr` 等）外只看得到明確綁定的路徑：快照、leanc include 目錄、工具自己的安裝目錄、`build/` 與 `raw/` |
| 反覆提交同一個補丁 | 候選雜湊去重（cycle detection），不重新驗證、計入回合 |
| 讓結果變成 UNKNOWN/TIMEOUT 以「消除」反例 | `is_improvement` 規則：不確定結果不算改善，會被還原（例外：沒有形式化關卡時全部必要關卡通過；證明修復中未證明目標嚴格減少且沒有新增）；沒有完整判決的關卡（未執行、`ERROR`、`TIMEOUT`、沒有列出目標的 INCONCLUSIVE、留下未檢查部分的 FAIL）的失敗不算已修正 |
| 在只剩 inductive 證明未通過的回合修改 C 程式碼（例如把長度夾小）換取 `VERIFIED_INDUCTIVE` | `CONTRACTS_ONLY_ROUND`：這種回合只能改 `inductive.contracts`（驗證前拒絕）；`INDUCTIVE_CODE_EDIT`：`inductive` 在修復開始時沒有通過時，任何回合中改了 C 程式碼又通過 `inductive` 的候選在驗證後被拒絕，不接受、不寫回 |
| 寫一個工具「證明得了」但其實是假的迴圈契約（有副作用的子句、漏掉寫入的 assigns、沒有 decreases、用巨集藏副作用） | 子句白名單文法在任何工具執行前拒絕副作用與巨集；decreases 必填；契約從不被假設，CBMC 以 DFCC 證明 base、step、assigns、decreases；失敗是 `UNKNOWN` |
| 以可編輯碼捕獲可信的複製模型或 harness 函式（同名 static、巨集命名、`leanc_` 前綴） | inductive 關卡在連結前比對各單元的符號表（可信單元與可編輯單元都定義的函式或物件 → `ERROR`），先連結可信單元，連結後檢查符號表：可信名稱綁定自己的定義、沒有 `$link` 重新命名、可編輯碼沒有 `leanc_` 名稱 → `ERROR` |
| 讓迴圈沒有契約，只被有界展開 | DFCC 之後仍沒有契約的迴圈 → `loop_without_contract`，CBMC 不執行 |

## 函式庫模型

CBMC 5.95.1 的模型與 glibc 2.39（x86-64，clang 18）的比較。「較窄」表示模型漏掉 C 標準或 glibc 容許的結果，可能造成錯誤的通過。「量測」欄
是製作此表時以原生程式與 CBMC 查詢得到的結果。`tests/test_library_models.py` 以 `tests/fixtures/library_models/` 的程式重新檢查可以呼叫的函式：
原生執行與 CBMC 都符合同一份參考（`rand`、`random`、`time`、`abort`、`exit`、`_Exit` 只在 CBMC 中），自己的模型容許量到的結果並回報違規的呼叫；
標為「拒絕呼叫」的列沒有測試。使用的模型與被拒絕的呼叫列在 `details.library_models`
（`own`、`refused`；原因代碼 `unmodelled_callee`）。

| 函式 | CBMC 的模型 | 量測 | 處理 |
|---|---|---|---|
| `strcmp` `strncmp` `strcasecmp` `strncasecmp` | 較窄：只有 -1、0、1 | glibc 傳回字元差（-2、255）；同一程式中 clang 把 `strcmp("a", "c")` 算成 -1，glibc 傳回 -2 | 自己的模型：每次呼叫各自傳回正負號正確的任意值，`INT_MIN` 除外 |
| `memcmp` | 較窄：恰為第一個不同位元組的差 | 沒有 AVX2 的 glibc 在 n = 2 傳回 209715200、n = 4 到 16 傳回 ±1；clang `-O2` 展開為 ±1 | 同上；引數看得出是含填充位元組的記錄，或經由指標呼叫而看不到引數時拒絕 |
| `strcat` `strncat` | 較窄：目的是 struct 中較後面的成員陣列、原有字串長度未知時，寫入的字元全部遺失；`strncat` 的重疊檢查從 `dst` 開頭算起，漏掉結尾之後的重疊，`strcat` 拒絕同一物件內的來源 | `strcat(r->nick, s)` 之後 `r->nick` 在 CBMC 中不變（語料 `atk2/m19_text_added_to_a_later_member`）；同一行文字：glibc 得到 8 個字元，模型 10 個 | 自己的模型：寫入每個字元；讀取的位元組不可以是寫入的位元組，`strncat` 也不可以讀取它所延長的文字 |
| `strcpy` `strncpy` | 相同，但拒絕正確的複製：`strcpy` 拒絕同一物件內的來源，`strncpy` 要求距離 n，即使文字較早結束 | `strcpy(user->full, user->first)`、把表格的各列上移，在 CBMC 中是反例（語料 `ctl/ft1x_names_of_one_struct`） | 自己的模型：讀取的位元組不可以是寫入的位元組（`strncpy` 總是寫入 n 個）；若程式有任何文字經由 Lean C 看不到全部陣列的指標複製（函式指標、由 struct 或一列得到的字元指標、存在記憶體中的指標、疊放的 struct、假設中的複製），同一物件內的複製是 `UNKNOWN`，因為成員陣列檢查看不到那裡的越界（語料 `atk2/ft3_mark_copied_through_a_function_pointer`，`tests/test_unseen_texts.py`）；7 位元組緩衝區的所有內容、位置與 n 和單純的模型及 glibc 比較（`tests/test_text_overlaps.py`）。ASan 不回報 `strncpy` 補的零覆蓋來源，也不回報位於目的結尾的空來源；它會把緊接在 `strncat` 所寫文字之後的來源當成重疊 |
| `realloc` | 較窄：大小 0 從不傳回 `NULL`；從不傳回原位址 | glibc：大小 0 釋放並傳回 `NULL`；縮小時位址不變 | 自己的模型：兩者都可能；原地成長無法表示（已知缺口）。CBMC 的複製連同舊區塊結尾之後的內容一起取走，`realloc` 增加的位元組因此可能一定是 0、一定是先前較長區塊的值，或全部相同（增加的 `int` 不可能是 77）；自己的模型只寫入舊區塊的位元組，增加的位元組為任意值（語料 `atk2/hb2` 與 `atk2/hb6` 至 `atk2/hb9`） |
| `putchar` | 較窄：傳回引數本身 | glibc 傳回 `(unsigned char)c`：300 → 44、-5 → 251 | 自己的模型 |
| `puts` `fputs` | 較窄：不讀字串（`fputs` 只讀第一個位元組） | 沒有結尾的字串通過 | 自己的模型：字串必須在物件內（引數寫的是成員陣列或矩陣的一列時，在該陣列內）結束，字串常值不需要展開；`stdout`、`stderr` 以外的串流必須是整個可讀的 `FILE`（沒有開啟過的 `FILE` 物件未偵測，glibc 在那裡當掉） |
| `printf` `fprintf` | 較窄：不讀 `%s` 的字串、不寫 `%n`；傳回值任意 | `%n` 之後變數不變；沒有結尾的字串通過 | 格式必須是字串常值且不含 `%n`，每個引數的型別必須是轉換所讀取的（否則 x86-64 上後面的引數會移位，`%s` 會讀到別的引數）；自己的模型：`%s` 的字串必須在物件內（引數寫的是成員陣列或矩陣的一列時，在該陣列內）或精度內結束；串流同 `fputs`。inductive 關卡中 `%s` 的引數必須是字串常值（DFCC 在具名參數之後插入自己的參數，之後的引數都移了一位） |
| `fputc` `putc` `putchar_unlocked` | 沒有 | glibc 傳回 `(unsigned char)c` 或 `EOF` | 自己的模型；串流同 `fputs` |
| `snprintf` `sprintf` | 沒有 | 3,000 種隨機格式、1,200 萬次呼叫與 glibc 2.39 完全相同（每個位元組、傳回值、大小 0 與 `NULL`）；CBMC 中 1,000 次呼叫相同 | 自己的模型：由程式中的字串常值格式產生，寫出確切的文字；`%p` 是長度 3 到 18 的任意文字。緩衝區、字串引數、重疊與傳回值超過 `int` 都是斷言；呼叫寫出的陣列是成員或矩陣的一列時，Lean C 在呼叫處另外檢查該陣列的長度，條件運算式的兩個分支，以及經由區域指標變數、參數或函式傳回值到達的成員陣列也一樣（從另一列起算而超出矩陣的列 `&rows[0] + k`、由轉型得到的矩陣的列也會被找出；語料 `gaps/s5_text_of_a_row_counted_from_another`）；陣列中的一個結構（`(char *)&list[k]`）只檢查整個成員陣列或變數（語料 `gaps/s6_text_of_a_struct_in_an_array`），經由函式指標呼叫的 `puts`、`atoi` 等只檢查整個物件，與 `strcpy` 相同。結構末尾長度為 0 或 1 的陣列只有經由指標（`p->data`）才可以更長，union 中的 `u.item.data` 以宣告的長度為準（請宣告為 `char data[]`）。看不出指標指向什麼時（`__typeof__`、`float *`、有兩種意義的 `typedef` 名稱）在所有讀寫文字的呼叫中拒絕。其他轉換、旗標、長度或引數型別拒絕；inductive 關卡一律拒絕 |
| `malloc` `calloc` `realloc` 的區塊大小 | 錯誤：從大小運算式中的 `sizeof` 猜元素的型別與個數，並把與其他常數相乘或經轉型改變的 `sizeof` 仍當成該型別的大小 | `malloc((n + 1) * 2 * sizeof(int))` 只有一半（正確的程式得到反例）；`malloc(n * (unsigned char)sizeof(char[260]))` 每個元素 260 位元組而不是 4（漏掉越界寫入） | 兩個配置器一律由自己的模型回答，並斷言物件的大小等於要求的大小（CBMC 的指標檢查使用同一個值）。先用帶元素型別的區塊；只要有一個斷言不成立或未能判定，或 CBMC 在該次執行中失敗，該次執行的任何結果都不採用，改用位元組陣列的區塊重跑（大小恰為所要求的，`tests/fixtures/library_models/allocations.c`）；重跑後仍不成立則為 `ERROR`，未能判定（記憶體用盡）則同其他未判定的性質：反例有效，不會通過。程式呼叫記憶體函式時直接使用位元組陣列，呼叫 `realloc` 時通常也是；harness 直接呼叫 `__CPROVER_allocate` 時拒絕。大小不是常數而第一次執行太久或用盡記憶體時，改為每個實際出現的大小各一個常數大小的區塊；只有同一次執行證明沒有其他大小時，其結果才算數（`tests/test_listed_blocks.py` 以同一批正確與錯誤的程式比較兩種區塊） |
| `calloc` 區塊的內容 | 較窄：大小執行時才知道的區塊，其零與之後寫入的常數合為一個常數；同一個位元組再次寫入時，陣列理論要求新舊兩個值同時成立，兩者不同的執行路徑因此消失 | `s->kind = 1; s->limit = 10; s->kind = kind;` 之後只剩 `kind == 1`，錯誤的程式通過（語料 `atk2/hb10` 至 `atk2/hb13`） | 自己的模型：第一個位元組寫入只有求解器才知道的 0，CBMC 因此不再把區塊當作常數。大小為常數的區塊不受影響，保留其常數。`cbmc` 關卡先讀取 CBMC 方程式中的位元組寫入：沒有任何寫入涵蓋先前寫入的位元組時，也保留零（否則在空表中尋找名稱的程式會因未知的指標被拒絕，語料 `ctl/hb15x`）；每段給出判定的文字都重新決定一次，清單無法讀取時不保留 |
| `malloc` `calloc` `realloc` 與輸出函式的 `errno` | 較窄：從不改變 `errno` | 配置失敗時 glibc 設為 `ENOMEM` | 程式使用 `errno` 時由自己的模型改為任意正值或不變；配置是否失敗由 `malloc_may_fail` 決定 |
| `tolower` `toupper` | 負值引數（`EOF` 除外）不同 | glibc 把 -5 傳回為 251 | 自己的模型：引數必須是 `EOF` 或 `unsigned char` 的值 |
| `isdigit` 等 `<ctype.h>` 函式與巨集 | 函式較窄：只傳回 1；巨集所讀的 `__ctype_b_loc()` 沒有模型 | glibc 傳回類別的位元（`isdigit` 為 2048），clang 在 `-O2` 把函式算成 1 | 自己的模型，C locale（程式也呼叫 `setlocale` 或 `uselocale` 時拒絕，不論 harness 給它們什麼函式本體）：巨集讀 glibc 的表，函式傳回任意正值或 0；引數必須是 `EOF` 或 `unsigned char` 的值。`tests/test_number_models.py` 與 `numbers.c` 比較每個引數。表只能以巨集的形式讀取，其他用法拒絕（CBMC 不回報對常數物件的寫入） |
| `strtol` `strtoll` `strtoul` `strtoull` `atoi` `atol` `atoll` | 錯誤：沒有數字時 `endptr` 停在空白與正負號之後，溢位時不寫 `endptr`，只讀 31 個字元；`strtoul` 等沒有模型 | `strtol(" x", &end, 10)`：glibc 的 `end` 是字串開頭，CBMC 的是 `x` | 自己的模型：值、`endptr` 與 `errno` 都與 glibc 相同（`_GNU_SOURCE` 時的 `0b` 也是；`tests/test_number_models.py` 把模型編譯為 C，與 glibc 比較數百萬次）；底數必須是 0 或 2 到 36，`endptr` 不能在字串之內，`atoi`、`atol`、`atoll` 的數必須能放進傳回型別；引數寫的是成員陣列或矩陣的一列時，文字必須在該陣列內結束（在所有引數都算完之後檢查，因為函式那時才讀文字） |
| `div` `ldiv` `lldiv` | 沒有模型 | | 自己的模型：C 的 `/` 與 `%` |
| `__atomic_test_and_set` | 旗標值不是 0 或 1 時較窄 | 只有 1 視為已設定 | 自己的模型 |
| `memcpy` `memmove` `memset` `__builtin_memset` `bzero` | 較窄：大小不是常數而目的物件的元素大於一個位元組時，最後一個元素保持原值；固定位移從成員中間開始、寫過成員邊界，或目的可能是兩個不同型別的物件時，也會漏掉位元組 | `memcpy(copy, words, count * sizeof copy[0])` 之後，`copy[count - 1]` 在 CBMC 中仍是舊值 | 自己的模型：對 `tests/test_library_stores.py` 中的形狀（陣列、記錄、union、堆積區塊、兩個物件之一），與逐位元組的迴圈在所有大小與位置上相同，其他形狀以隨機程式與原生執行比較；`bzero` 呼叫自己的 `memset`；程式呼叫其中之一時，大小不是常數的區塊是位元組陣列 |
| `free` `strlen` `strchr` `strrchr` `abs` `labs` `llabs` `htonl` `htons` `ntohl` `ntohs` `fabs*` `copysign*` `rand` `random` `time` `abort` `exit` `_Exit` 與記憶體柵欄 | 相同或較寬（NaN 的正負號與酬載除外） | 所有長度 3 以內的字串與取樣的數值 | CBMC 的模型 |
| `INFINITY` `HUGE_VAL` `HUGE_VALF` `NAN` `nan("")` | 值相同，但模型以除以零算出，常數運算式中也不是常數 | `double best = INFINITY;` 被回報為除以零；函式內的 `static double low = INFINITY;` 使 CBMC 停止；`NAN` 的位元不同 | 在 CBMC 讀取的文字中直接寫出常數，位元（包括 `-NAN` 的正負號）與 clang、gcc 相同（`leanc/rules/number_macros.py`、`tests/test_number_macros.py`）；其他文字的 `nan("1")` 拒絕。專案自己寫的除以零照常回報 |
| `isfinite`、`isgreater` `isgreaterequal` `isless` `islessequal` `islessgreater` `isunordered`、`isinf`、`fpclassify` | `isfinite` 沒有模型；比較巨集使 CBMC 中止；`isinf` 與 `fpclassify` 把引數計算多次 | `isinf(*at++)` 在無限大時多走一步（語料 `atk2/nv1_open_ends_rounded_up`） | 改寫為 CBMC 自己的運算，每個引數只計算一次；與 clang、gcc 比較邊界值與隨機位元 |
| `_mm_subs_epi16` `_mm_subs_epu16` `_mm_adds_pi16` `_mm_cvtsi128_si32` `_mm_extract_epi16` 等所用的 `__builtin_ia32_*`（完整清單在 `leanc/rules/library_models.py`） | 相同 | 與純量計算比較所有輸入；`_mm_extract_epi8` 的 `__builtin_ia32_vec_ext_v16qi` 結果不同 | CBMC 的模型；`__builtin_ia32_vec_ext_v16qi` 拒絕 |
| `memchr` `strnlen` `strstr` `fputc` `putc` | 沒有模型 | | `INCONCLUSIVE`（沒有函式本體） |
| `sqrt` `exp` `pow` `floor` `ceil` `trunc` `round` `rint` `fmin` `fmax` `setlocale` `__isinf` `__signbit` `rand_r` `strerror` `gmtime` `__builtin_abs` | 較窄 | `sqrt(47558.0)`、`exp(1.0)`、`pow(3, 2) = 9` 的真正結果不可達；零的正負號；`__builtin_abs(INT_MIN)` 不回報 | 拒絕呼叫 |
| CBMC 有模型的其他函式 | 未量測 | | 拒絕呼叫 |
| 上列任何函式，但程式碼自行宣告了不同的型別 | CBMC 對寬度相同的 `int` 與 `float` 只發出警告並轉換數值，編譯出的程式則讀另一個暫存器 | `extern float atoi(const char *);` | 引數或傳回值的浮點與整數不符時拒絕；寬度不同時 CBMC 失敗（`TOOL_ERROR`） |

## V2：契約、模型與證明的信任邊界

| 產物 | 信任 | 規則 |
|---|---|---|
| ACSL 契約（受保護標頭中目標函式原型前） | 可信（批准、雜湊鎖定） | WP 只對它證明；可編輯檔中目標函式的任何契約都被拒絕（Frama-C 會合併契約，`requires \false` 會讓一切 vacuous） |
| 受保護標頭中的 `axiom`、匯入的 Why3 模組（`import why3: ...`）、admit 子句、內嵌組合語言（Frama-C 認為它只改變其列出的輸出）、沒有函式本體的函式的契約 | 可信（批准、雜湊鎖定），未經證明 | WP 直接採用；PASS 之後 Frama-C 的性質報告（`-report`）把它們逐條寫進 `PROVED` 的 `assumptions`（`axiom` 只列名稱；Why3 模組的公理不在該報告中，模組名稱與內嵌組合語言的位置取自 Frama-C 前處理後的文字），Frama-C 自己標頭的只列函式名稱與數量；無法列出時會明說，判決不變。Lean C 載入 WP 的更正模組自己也 admit 一條子句，`assumptions` 在清單之前寫明：非 static 且被取位址的區域變數，在呼叫該函式之前不是物件。遞迴邏輯定義、`inductive` 述詞，以及既沒有定義也沒有 `reads` 子句的述詞或邏輯函式（WP 認為它與指標參數所指的記憶體無關）不在該報告中 |
| 可編輯 C 中的 ACSL | 不受信任 | 只允許 loop invariant/assigns/variant、assert/check、static helper 契約、非遞迴有本體的 predicate/logic、lemma；`admit`、`axiom`、`ghost`、`inductive`、巨集展開技巧一律拒絕 |
| Lean 模型與定理敘述 | 可信（批准、雜湊鎖定） | 由可信 checker 確認證明常數的型別**正好**是批准的敘述；checker 原始碼只 import Lean 工具鏈模組（`Lean.CoreM`、`Lean.Replay`、`Lean.Util.CollectAxioms`）、以 `lean --run` 執行，規格與證明模組由 `importModules` 當資料載入（不執行初始化程式、不載入擴充），因此證明檔定義的名稱不能改變 checker 的意義；規格與證明模組的所有宣告先在只含工具鏈模組的環境中由 kernel 重新檢查（歸納型別、遞迴子與 `Quot` 使用 kernel 自己產生的紀錄，而非編譯後模組中儲存的），證明再於該環境對照批准的敘述；PASS 時列出前提互相矛盾的定理（`grind` 能找到的），這是批准者的錯誤，不改變判決；收集公理時走訪同名常數在每個已載入模組中的副本（`importModules` 對重複的定理只保留一份本體）；編譯後模組中若有常數的儲存名稱與其內容所載名稱不一致，或同一名稱在同一模組內儲存兩次，所有定理都不算已證明；checker 的輸入由 gate 寫入的 JSON 請求檔傳入，panic 視為 ERROR |
| Lean 證明 | 不受信任（AI 撰寫） | kernel 檢查 + `leanchecker` replay；PASS 之前由第二個 kernel（`con-ron`）從頭重查每個證明與它依賴的所有宣告（包括編譯後的規格模組）：它拒絕就不能 PASS，它無法檢查則只寫進 assumptions；只接受 `propext`/`Classical.choice`/`Quot.sound`；證明若依賴編譯後模組中標記為 `unsafe` 或 `partial` 的常數（replay 會略過這類常數），不算已證明；禁止 `sorry`、`axiom`、`unsafe`、`native_decide`、`set_option`（少數除外）、metaprogramming、新 instance/notation/macro；在沙箱中編譯（Lean 編譯期可以執行程式碼） |
| C++ 原始碼 | 不受信任 | C++ 完整性規則：禁止例外、RTTI、coroutine、全域建構子、`[[noreturn]]`、取代 `operator new/delete`、寫入 `std`、`#include` 前的 `#define`；外部符號必須由受保護標頭宣告 |

## Inductive profile（opt-in）的信任邊界

| 產物 | 信任 | 規則 |
|---|---|---|
| inductive harness（`inductive.harness`） | 可信（批准、雜湊鎖定） | 它就是 inductive 的形式化規格：狀態不變量（`LEANC_ASSUME`）、claimed 呼叫與之後的斷言。結構規則見 [spec-format.md](spec-format.md)，違反是 `ERROR` |
| 迴圈契約檔（`inductive.contracts`） | 不受信任（模型或人的提案） | 白名單子句文法；只有呈現結果插入 `cbmc --preprocess` 輸出；CBMC 證明每個子句，沒有子句被假設；修改它不影響批准 |
| 複製模型 `leanc/data/runtime/inductive_models.c` | 可信（Lean C 自帶） | `memcpy` / `memmove` / `memset` 保留 CBMC 5.95.1 函式庫的前置條件（`memcpy` 不重疊、來源 `r_ok`、目的 `w_ok`），`n > 0` 時以 `__CPROVER_havoc_slice`（DFCC 在這裡對照 assigns）與前後的 `__VERIFIER_leanc_before_store`、`__VERIFIER_leanc_after_havoc`（補上它漏掉的位元組）讓目的內容任意；都不能拿掉（只斷言的模型會隱藏依內容而定的缺陷，CBMC 自己的 havoc 會漏掉最後一個元素） |
| 範圍模型（`leanc/data/runtime/library_models.c` 的 `__CPROVER_contracts_write_set_havoc_slice`） | 可信（Lean C 自帶） | 契約含 `__CPROVER_object_upto` 時連結到 verify 程式，取代 DFCC 自己讓範圍變為任意值的函式：CBMC 5.95.1 的那一個在大小不是常數時漏掉位元組。模型以斷言檢查範圍內的任一位元組都已改變；大小未知的堆積區塊中，範圍在元素中間結束或位於一個元素之內（堆積上矩陣的一列）時斷言失敗 → 以位元組陣列的區塊重跑；仍失敗則為 `contract_rejected` |
| 函式庫模型 `leanc/data/runtime/library_models.c` | 可信（Lean C 自帶，兩個 CBMC 關卡共用） | 有界關卡只在程式呼叫其中的函式時加入；inductive 關卡一律連結（`trusted_2_library`），因為複製模型使用其中的函式；見「函式庫模型」 |
| WP 證明的原生核對（`leanc/data/runtime/contract_inputs.c`、`e_acsl_clauses.h`，Frama-C 的 E-ACSL） | 只能阻擋 `PROVED`，不能產生它 | 產生輸入、執行目標函式並計算標註；證明與執行結果不一致 → `UNKNOWN`。受測程式碼在同一行程中執行，理論上能隱藏不一致；E-ACSL 已知會讀錯的子句（見 `.claude/rules/wp-runs.md` 的 wp native runs）不算不一致 |
| `cbmc`、`goto-cc`、`goto-instrument` | 獨立裁判（版本鎖定） | 三者的版本行都必須恰好有一個 `(cbmc-X.Y.Z)` 標記、彼此相同且屬於 `TESTED_INDUCTIVE_CBMC`（只有 5.95.1），`goto-cc` 必須以 gcc 身分執行；否則 `ERROR` |

### 關卡信任什麼、檢查什麼

* **只用 DFCC（D1）**：`goto-instrument --dfcc main --apply-loop-contracts`。從不使用 `--loop-contracts-file`（它接受有副作用的子句：
  量測到錯誤的通過），也從不使用不帶 `--dfcc` 的 `--apply-loop-contracts`（函式庫的寫入，例如 `memset`、`free`，不會對照 assigns
  檢查：量測到錯誤的通過）。
* **子句只以呈現結果進入工具（D2）**：契約子句由 `leanc/lang/c_expr.py` 解析成資料結構，只有完全加括號的呈現結果被插入
  `cbmc --preprocess` 的輸出；子句中不能有巨集名稱，所以沒有巨集展開的攻擊面。
* **連結前比對各單元的定義**：goto-cc 5.95.1 連結兩個定義同一外部函式的單元時只保留一個本體且不輸出訊息，可編輯的初始值也會取代
  harness 的暫定定義（實測：harness 定義的輔助函式取代了可編輯程式碼中同名、有錯誤的函式，結果是 `VERIFIED_INDUCTIVE`）。所以連結之前，
  Lean C 讀取每個單元單獨編譯後的符號表：可信單元（複製模型、harness 及其標頭）與可編輯單元都定義的函式或物件是 `ERROR`，
  `static` 定義與來自同一標頭行的定義也不例外。
* **inductive harness 的隱式 int 檢查**：CBMC 把沒有型別說明符的宣告（`extern nondet_len();`）默默當成 `int`，輸入就只涵蓋 `int` 的值。
  `inductive` 關卡在插入任何內容之前，以 gcc 對 harness 的兩份前處理文字做與 `cbmc` 關卡相同的檢查；帶標記的診斷或帶原始碼位置的
  gcc `error:` 都是 `ERROR`。
* **行標記檢查**：CBMC 依行標記記錄每個符號的檔案，而綁定名稱與拒絕宣告 `__CPROVER_` 名稱的檢查都依檔案讀取符號。`inductive` 關卡在編譯
  之前檢查每個可編輯單元與 harness 的前處理文字：位於名稱為空、或以 `<` 或反斜線開頭的行標記之下的文字，以及任何不是位於前處理器
  所寫的行標記、`#pragma` 或 `#ident` 行開頭的 `#`，都是 `ERROR`（CBMC 5.95.1 還接受前面有空白、位於行中間、或帶 `line` 字樣的行標記）。
  `#pragma CPROVER` 行（前處理器會把 `_Pragma` 運算子寫成這種行）同樣是 `ERROR`：受保護標頭檔中的 `#pragma CPROVER check push` 加
  `check disable "bounds"` 會讓 CBMC 對包含它的單元其餘部分關閉該檢查，而完整性關卡的 pragma 規則只讀可編輯程式碼。
* **兩個前端讀法不同的字**：harness 與受保護標頭檔中的 `_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type`、`__auto_type`、
  `__builtin_constant_p`、`__builtin_object_size`、CBMC 自己計算而忽略其函式本體的 `__popcnt` 與 `__lzcnt` 系列名稱、`mode` 等 CBMC 忽略的屬性、clang 丟棄而 CBMC 保留為名稱的字、`__PRETTY_FUNCTION__`、屬性中圓括號
  不成對的常值、延伸到 `#pragma` 行的屬性、陣列指定初始化的範圍 `[0 ... 7]`（CBMC 只設定第一個元素）、`target` 等四個選擇指令集的屬性，以及 pragma `clang fp`、
  `clang attribute`、`STDC FENV_ROUND`，`cbmc` 關卡在 verify 文字的專案行中
  尋找（`INCONCLUSIVE`），`wp` 關卡在 clang 讀到的文字中尋找（`INCONCLUSIVE`），`inductive` 關卡在 harness 的文字中尋找（`ERROR`）；可編輯程式碼中則是完整性關卡的 `TOOL_DIVERGENCE`。系統標頭檔的
  文字依行標記略過（harness 自己寫的行標記由專案文字比較拒絕）；
  `typeof` 的運算元只接受名稱、成員、元素、呼叫、型別轉換、常數與算術：CBMC 給比較與邏輯運算 `_Bool`（語料 `gaps/c2_typeof_comparison`）、不提升 `c ? a : b`；
  後接數字的八進位跳脫序列、`\e`、帶大括號的 `\x{41}` 等 CBMC 解碼不同的跳脫序列也拒絕（語料 `atk2/y1_octal_escape`）。以 `sizeof` 寫出的大小由大小常數的核對拒絕（語料 `gaps/c1_conditional_type`）。受保護標頭檔或 harness 中被執行到的
  `__builtin_unreachable()` 沒有規則偵測：CBMC 5.95.1 越過它繼續執行而不檢查，只有原生重放的輸入執行到它時才會拒絕（語料 `gaps/u1_unreachable_header`）；
  harness 自己給編譯器內建函式寫的函式本體也沒有規則偵測，CBMC 忽略它；同樣只有原生重放執行到結果不同的輸入時才會拒絕（語料 `gaps/u2_builtin_body_harness`）。
  函式外、常數物件背後可以改變的複合字面值（`static struct s *const p = &(struct s){1};`）則由三個關卡拒絕：clang 18 一律讀到初始值，CBMC 與 WP 讀到之後寫入的值（語料 `atk2/c7_write_behind_a_const_pointer`、`atk2/w57_literal_behind_a_const_pointer`、`atk2/c8_counter_in_a_copied_literal`、`atk2/w58_frame_in_a_copied_literal`、`ctl/j42_table_of_const_literals`）。
* **格式不同的型別字詞**：CBMC 5.95.1 以不同於 gcc 與 clang 的大小、對齊或精度處理 `__bf16`、`_Float32x`、`_Float64x`、`__float80`、
  `_Float128x`、`_Decimal32/64/128` 與 `_Complex`（含 `__complex__`、`__complex`）；`inductive` 關卡在每個可編輯單元與 harness 的
  前處理文字中拒絕它們（`ERROR`），建置標準不是 gnu 標準時也拒絕可編輯單元中的 `asm` 與 `typeof`。這會拒絕誠實的專案
  （`_GNU_SOURCE` 下的 `<stdlib.h>`/`<math.h>`、`<immintrin.h>`、`<complex.h>`）。有界的 `cbmc` 關卡只在專案行中拒絕這些字詞（不讀系統標頭檔的宣告），
  並另外拒絕 `_Float16`。
* **`long double` 與 `_Complex`**：CBMC 5.95.1 在 x86-64 上把 `long double` 當作 IEEE binary128，編譯器使用 80 位元 x87 格式；`_Complex` 的對齊與
  乘積也不同。行為取決於它們的程式碼曾重現為 `VERIFIED_BOUNDED` 與 `VERIFIED_INDUCTIVE`，現在與其他兩個前端讀法不同的字一樣被拒絕（含 `L` 與虛數
  常數、`__builtin_...l`、系統標頭檔以它們宣告的名稱；`sizeof`、`_Alignof`、`_Alignas` 除外）。這會拒絕誠實的 `long double` 程式碼。
* **可信單元先連結、再檢查符號表（D7、D19）**：goto-cc 先編譯可信單元（複製模型、harness，以及程式呼叫時的函式庫模型），再編譯可編輯單元；連結後
  `goto-instrument --show-symbol-table` 讀出每個符號的檔案、file-local 屬性與值。可信單元定義的每個名稱，連結後必須仍綁定該單元的
  定義；不能存在 `<可信名稱>$link<N>`（兩個 static 也一樣）；可編輯檔中不能有 `leanc_` 名稱（前處理後的文字與符號表都檢查）；
  原始檔不能宣告 `__CPROVER_` 名稱；claimed 函式必須定義在可編輯檔中且不是 static；`main` 必須由 harness 定義。違反任何一項都是
  `ERROR`，兩種連結順序下的捕獲都會被抓到。
* **未宣告的函式從不 PASS（D18）**：goto-cc 以 `--verbosity 2` 執行，`function 'f' is not declared` 警告是 `undeclared_function`
  （`INCONCLUSIVE`）。否則未宣告的 `nondet_ulonglong()` 只產生 `int` 範圍的值，2^40 才出現的缺陷會通過（量測）。
* **殘留迴圈在 CBMC 之前停止（D9）**：DFCC 之後，`<builtin-library-*>` 與 harness 以外仍沒有契約的迴圈是 `loop_without_contract`
  （`INCONCLUSIVE`），CBMC 不執行；harness 函式中的迴圈若由帶契約的迴圈執行，也是如此。
* **證據（D10）**：verify 執行是 `cbmc dfcc.goto --no-library <強制檢查> --retain-trivial-checks --unwind U --unwinding-assertions
  --no-self-loops-to-assumptions [--object-bits N] --json-ui`，U = max(`verification.unwind`, 最長的 assigns 清單 + 2)。每個契約
  必須對應恰好一個 CBMC 迴圈，並有 `loop_invariant_base`、`loop_invariant_step`、`loop_decreases`、`loop_assigns`、
  `loop_step_unwinding` 五個類別，否則 `ERROR`（harness 走不到的契約是 `contract_rejected`）。CBMC 無法判定的性質、harness 斷言
  沒有出現在 CBMC 的性質清單中（斷言機制被覆寫）是 `ERROR`。未成立的性質是 `INCONCLUSIVE` 加原因代碼；這些失敗的 kind 是
  `unproved`，**從來不是反例**（狀態是任意的，真實執行可能到不了），關卡也從不 `FAIL`。
* **vacuity（D11、G3）**：vacuity 執行把每個探針變成必須失敗（可達）的斷言：harness 的 `LEANC_REACH` 位置、claimed 函式入口的
  `leanc_function:<f>`、帶契約迴圈本體開頭的 `leanc_loop:<file>:<line>`、harness 中每次 claimed 呼叫之後的 `leanc_return:<f>`。
  任何探針沒有到達都是 `vacuous_harness`；Lean C 沒有插入的探針出現在報告中是 `ERROR`。
* **harness 結構（D4、G1）**：每條路徑最多一次 claimed 呼叫、claimed 呼叫之後沒有假設、claimed 函式之前不執行可編輯碼，都由插入
  harness 副本與可編輯函式入口的斷言逐路徑檢查；其餘結構規則在建置時檢查。違反都是 `ERROR`。
* **只用強制檢查（D12）**：`MANDATORY_CHECKS`（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、
  `undefined-shift`）。從任意狀態出發，合法的模運算環繞與洩漏沒有意義；`verification.checks` 的額外類別只有有界結果，範圍中逐項
  列出。
* **版本鎖定（D13）**：上述語意只對 CBMC 5.95.1 量測過。真實工具測試鎖定量測到的語意：DFCC 下函式庫寫入對照 assigns、decreases
  必填、非 const static 從任意值開始而 const static 保留初始值、havoc 的效果、有副作用子句被拒絕、static `leanc_` 函式的捕獲、
  claimed 呼叫之後的 sloppy 假設（`tests/test_inductive_soundness_semantics.py`、`tests/test_inductive_soundness_rules.py`）。
* **執行時機**：和 `sanitizer`、`cbmc`、`wp`、`lean` 一樣只在完整性關卡通過後執行；和其他形式化關卡一樣，執行前在快照上重新檢查
  批准。工具在沙箱中執行（沙箱啟用時），只讀快照、只寫 `build/`、`raw/`、`logs/`。
* **修復（D14）**：`inductive` 是證明關卡。只剩證明關卡未通過、且其中包含 `inductive` 的回合只能改契約檔（`CONTRACTS_ONLY_ROUND`）；
  `inductive` 關卡在修復開始時沒有通過時，改了 C 程式碼又通過 `inductive` 的候選在驗證後被拒絕（`INDUCTIVE_CODE_EDIT`），永遠不寫回。

### 攻擊與防線

多數攻擊在 CBMC 5.95.1 上量測過（輸入在 `tests/fixtures/inductive/attack/` 與 `tests/fixtures/inductive/pipeline/`，由 `tests/test_inductive_*` 重播）。

| 攻擊 | 沒有防線時的後果 | 防線 |
|---|---|---|
| 可編輯的 static 函式取可信模型的名稱（或以巨集命名的 static `memcpy`），在可編輯單元先連結時捕獲每個 `memcpy` | 4 GiB 級的堆積溢位得到 `VERIFIED_INDUCTIVE` | 可信單元先連結；連結後的符號表檢查；`leanc_` 名稱拒絕 → `ERROR` |
| harness 在 claimed 呼叫之後才 `LEANC_ASSUME` 不變量 | 保持性檢查變成 vacuous，ring buffer 的越界讀取通過 | claimed 呼叫之後的假設 → `ERROR`（同一函式內靜態檢查 + 逐路徑檢查） |
| 呼叫前縮小狀態（`r->fill = r->fill % 8;`）、提前 `return` / `goto`、`exit` / `abort` 類呼叫剪掉斷言所在的路徑 | 缺陷被隱藏 | `ERROR`（呼叫前寫入規則、`main()` 出口規則、路徑終止名稱規則） |
| 第二個 claimed 函式從第一個的結束狀態開始 | 後者只在縮小過的狀態上被檢查 | 每條路徑最多一次 claimed 呼叫 → `ERROR` |
| 可編輯碼在 claimed 函式之前執行（假設中的 predicate、setup 呼叫、claimed 呼叫的引數） | 可編輯碼能決定 claimed 呼叫的起始狀態 | 可編輯函式入口的插入檢查 → `ERROR` |
| harness 讀取由可編輯碼決定值的 const 物件 | 可編輯碼決定 harness 讀到的值 | `ERROR` |
| 不 claim 目標函式，只 claim 輔助函式 | `iset_insert` 的 `cap * 2` 溢位沒有被檢查 | 規格驗證器要求 `inductive.functions` 包含 `target.function` |
| 修復把長度夾小（`if (len > 0x7FFFFFFFu) len = 0x7FFFFFFFu;`） | 有缺陷的 sponge 通過 inductive 關卡 | `CONTRACTS_ONLY_ROUND`、`INDUCTIVE_CODE_EDIT`；人寫的同樣程式碼仍會通過（缺口） |
| 有副作用的子句、藏在可編輯巨集中的副作用 | `--loop-contracts-file` 接受有副作用的子句 | 白名單文法在任何工具執行前拒絕；只用 DFCC |
| `--apply-loop-contracts` 不帶 `--dfcc` | 函式庫對 assigns 以外物件的寫入沒有被回報 | 只用 `--dfcc main --apply-loop-contracts` |
| 沒有 decreases 的契約 | 不終止的迴圈通過 | decreases 必填 |
| 迴圈改寫範圍 `__CPROVER_object_upto(a, n * 4)` 的最後一個元素 | CBMC 保留該元素的舊值，錯誤的程式得到 `VERIFIED_INDUCTIVE` | 自帶的範圍模型 |
| 帶契約的迴圈呼叫含靜態區域變數的函式，或名稱以 `nondet` 開頭的函式；變數名稱以 `$object` 結尾 | DFCC 不檢查也不遺忘這些寫入：迴圈只像執行了兩次 | 定義迴圈的程式碼之語法樹與連結後的符號表 → `INCONCLUSIVE` |
| 帶契約的迴圈呼叫 harness 中含有迴圈的函式（例如記錄傳送次數的替身） | DFCC 拿沒有契約的迴圈與一個沒有人設定的寫入集比較，之後不再檢查：未列入 assigns 的寫入通過，迴圈只像執行了兩次（語料 `atk2/ft2_letters_counted_by_the_harness`） | 這種迴圈視為沒有契約 → `INCONCLUSIVE`（`loop_without_contract`） |
| 帶契約的迴圈緊接在條件跳躍之後（`if (c) { while (...) } else ...`；函式經由指標呼叫時還有 `if (c) goto x; for (; ...)`） | goto-instrument 把該跳躍改接到迴圈，`else` 分支從證明中消失，錯誤的程式得到 `VERIFIED_INDUCTIVE`（語料 `atk2/lc1_refusal_beside_a_loop`、`lc2_exit_in_front_of_a_loop`） | 每個迴圈（harness 的也是）在獨立區塊中，前面有一個恆成立的假設；連結後的程式再檢查每個迴圈開頭與 do 條件之前的跳躍 → `INCONCLUSIVE` |
| assigns 列出位元欄位，或漏列同一位元組中的鄰居 | 欄位保留舊值，鄰居的寫入沒有被回報（`atk2/lc3_flag_that_keeps_its_value`、`lc4_flag_beside_a_counter`） | 位元欄位沒有位址 → `contract_rejected` |
| 寫入跨到下一個位元組的位元欄位（`unsigned mode : 4, level : 8;`），assigns 只涵蓋第一個位元組（union 的 `char` 成員、`__CPROVER_object_upto(p, 1)`） | DFCC 只以欄位寬度比較第一個位元組，第二個位元組保留舊值（`atk2/lc13_level_in_two_bytes`） | 寫入之前先把整個 struct 寫回自己，與 assigns 比較 → `INCONCLUSIVE` |
| 可編輯程式碼使用插入文字的名稱（`lean_c_front`），或讀取自己的名稱（`sizeof(__func__)`）而該 static 函式會被改名 | 寫入落到插入的變數；CBMC 計算出另一個長度（`atk2/lc11_name_of_the_inserted_code`、`lc12_length_of_its_own_name`） | `lean_c_` 名稱 → `ERROR` 或 `contract_rejected`；這種函式不改名 → `INCONCLUSIVE` |
| 內層迴圈在第一輪就結束（也可能在輔助函式中，或只在條件中寫入），外層契約漏列它的一項 | DFCC 只在完整的一輪之後比較兩份清單（`atk2/lc5_position_moved_by_a_helper` 到 `lc7_blanks_read_by_the_condition`） | 迴圈之前、在自己的一條路徑上，把每一項與外層的清單比較 → `INCONCLUSIVE` |
| 以 `NULL` 或 0 作為可變引數函式的第一個額外引數（`mark(t, NULL)`） | DFCC 把可寫清單放在額外引數之後，函式收到的清單是空指標，寫入全部不檢查（`atk2/lc8_mark_with_a_closing_null`） | 連結後的程式中引數比參數多的呼叫 → `INCONCLUSIVE` |
| 任何一種讓歸納證明漏掉一段程式的錯誤 | 錯誤的斷言通過 | 第二道防線：同一個連結後的程式不帶契約、迴圈截斷後再檢查（最多約 10 秒）；失敗的檢查取消成功 |
| 契約涵蓋指標（`__CPROVER_object_whole(c)`），迴圈透過它寫入 | CBMC 的寫入沒有改變任何物件，指標檢查仍然通過 | CBMC 列出的寫入與指標目標 → `INCONCLUSIVE` |
| 契約涵蓋指標，迴圈在指標移動前後各讀取一次（`x = *p; p++; y = *p;`） | CBMC 讓兩次讀取得到同一個值，錯誤的程式得到 `VERIFIED_INDUCTIVE` | CBMC 依序列出的步驟：兩次讀取之間指標或可被指到的物件已改變，或沒有任何已知物件的指標在條件判斷中讀取後又被使用 → `INCONCLUSIVE` |
| 只斷言、不 havoc 的複製模型 | 依目的內容而定的索引缺陷被隱藏 | 模型必須 havoc 目的（`tests/test_inductive_models.py`） |
| harness 中未宣告的 `nondet_ulonglong()` | 2^40 處的缺陷通過 | goto-cc `--verbosity 2` → `undeclared_function` |
| harness 依 `LEANC_VACUITY_CHECK` 分支、宣告 `__CPROVER_assert` 參數 | vacuity 執行看到的是另一個程式；插入的檢查改呼叫 harness 程式碼 | 兩份前處理結果比對、`__CPROVER_` 宣告規則 → `ERROR` |
| claimed 呼叫之後的 `for (;;) {}` | 被變成假設，路徑被剪掉 | verify 執行使用 `--no-self-loops-to-assumptions`（展開斷言失敗） |

### 已知缺口

* **harness 強度（未偵測）**：`LEANC_ASSUME` 以外的 harness 程式碼也會縮小涵蓋的狀態，而且不列在範圍中：宣告的初始值、最後一個
  `LEANC_ASSUME` 之前的寫入、`main()` 第一次 claimed 呼叫之後的寫入（包括下一次 claimed 呼叫之前的寫入）、`main()` 沒有直接呼叫
  claimed 函式時其中的任何寫入、包住斷言的分支、helper 函式。列出的 `LEANC_ASSUME` 只是上界；結論只和 harness 的斷言一樣強，
  批准者必須審查整個 harness。
* **同一物件內的溢出（D8，未偵測）**：離開成員陣列但仍在同一物件內的存取，程式經由存在記憶體、整數、靜態變數或位址被取用的變數中的指標，經由
  轉成 struct 指標（或同一變數的另一個值如此轉換）的指標，經由函式指標或可變引數傳遞的指標，或在含複合字面值的運算式中讀寫元素時不會被
  回報；經由函式指標呼叫的函式庫函式，以及經由程式當作數字改動（在 union 中）的指標的函式庫呼叫也不會；經由存在記憶體中的指標呼叫 `strcat` 與 `strncat` 以外的函式庫函式時，若程式把它當作 struct 指標讀取，或也存有一個由別的東西
  （整個 struct 的位元組、union 的另一個成員）做出、指向同一陣列的指標，或呼叫由陣列的末端開始而另一個存起來的指標也指向該處，也不會；由表格的一列
  走到另一列、經指標到達的 struct 的最後一個陣列的末端（可能是彈性陣列）、離開不是陣列的成員的存取（`memcpy(&p->count, s, 8)`）也一樣；有界的 `cbmc` 關卡也一樣（`s.a[i]`、`p->a[i]`、`*(p->a + i)`、`q = p->a; q[i]` 與函式庫呼叫以陣列檢查，經由參數或函式傳回值也是）。
* **函式庫模型中的迴圈（D20，fail closed）**：`goto-instrument --dfcc` 自己連結 CPROVER 函式庫模型；呼叫 `strlen`、`strcmp`、`strncmp`、`strcasecmp`、`strncasecmp`、`strcpy`、`strncpy`、`strcat`、`strncat`、`strchr`、`strrchr`
  會產生假的寫入集失敗，這種程式碼永遠無法通過本關卡（不完備，從不是錯誤的通過）。`abs`、`malloc`、`free`
  沒有問題；Lean C 在插裝後的 `main()` 開頭呼叫 `free((void *)0)`，讓 DFCC 一定能連結 `free` 的模型。
* **仍被拒絕的正確程式（fail closed）**：迴圈中的 `malloc` / `free`；從位元組邊界開始的位元欄位列在 assigns 中（CBMC 在那裡是對的）；寫入可能跨位元組的位元欄位而 assigns 只涵蓋 struct 的一部分（即使涵蓋了該欄位）；會寫入的可變引數函式；
  可編輯程式碼中含 `break` 或 `continue` 的 `do { ... } while (0)`；從迴圈中呼叫自己、而深度是常數的函式；在離開內層迴圈途中改變的區域變數；受保護標頭檔中
  含迴圈的 inline 函式。除最後一項之外，訊息都寫明解決辦法。
* **第二道檢查只到界限為止**：不帶契約的執行看不到需要超過 `verification.unwind` 輪、或約 10 秒內算不完的反例，也看不到沒有斷言注意到的遺漏。
* **修復限制的殘留（D14）**：上述修復規則只限制修復代理。人寫的、在大尺寸下放棄正確性的程式碼（例如夾小長度），在只斷言弱性質的
  harness 下仍會得到 `VERIFIED_INDUCTIVE`；能讓 `inductive` 通過的正確程式碼修正也必須由人套用。
* **不是 `PROVED`**：`VERIFIED_INDUCTIVE` 永遠不會被提升為 `PROVED`；`PROVED` 只來自必要且通過的 `wp` 關卡。

## AI 生成的規格與 harness

`leanc spec draft` 產出的檔案一律寫在 `drafts/<id>/`，並標記 `provenance.origin: ai-draft` 與
「UNTRUSTED」檔頭；它們在人工審查並批准之前**不會**被任何驗證採用。模型給的介面標頭只接受目錄名稱不含點的相對 `.h` 路徑，
寫在 `drafts/<id>/` 之下；其他路徑不寫入，列在 `NOTES.md`。草案的 YAML 無法讀取或被規格 schema 拒絕時，錯誤與被拒絕的 YAML
會送回 provider 一次。批准 AI 草案時，
互動式確認會明確警告。系統不會自動批准任何東西；`scripts/run_experiments.py` 與測試會用
暫時的 `LEANC_HOME` 扮演審查者，批准的是人工撰寫的範例。

## 規格 → 證明義務

YAML 中的自然語言前置/後置條件本身**不會**被 CBMC 證明。轉換機制是：

* 前置條件 → harness 中的 `LEANC_ASSUME(...)`（CBMC `__CPROVER_assume`）；
* 後置條件、frame 條件、回傳狀態 → harness 中的 `assert(...)`；
* 安全性質 → CBMC 檢查類別（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`…）+ sanitizer；
* 輸入範圍 → harness 中的 assume。`verification.input_bounds` 只是給人看的紀錄：報告照原樣寫出並註明沒有與 harness 比對；報告另外逐條列出
  harness 前處理後的每個 `LEANC_ASSUME` / `__VERIFIER_assume`（檔案、行、條件），作為涵蓋狀態的上界（其他 harness 程式碼可以再縮小它；無法歸類時報告寫明「not listed」，
  不會印出空清單）；
* inductive profile：狀態不變量 → inductive harness 中的 `LEANC_ASSUME`；呼叫後的性質 → 其中的 `assert`；迴圈不變量 →
  可編輯的契約檔（只是提案，由 CBMC 證明）。

因此審查 harness 是批准流程中最重要的一步：它就是形式化規格。
審查者容易漏看的一字之差（`assert(rc = E)`、`LEANC_ASSUME(n = 8)`）由工具拒絕：有界關卡是 `UNKNOWN`，`inductive` 關卡是 `ERROR`（`harness_condition_assigns`；
未偵測的寫法見 [spec-format.md](spec-format.md)）。
檢查類別不包含的未定義行為：指標對齊（未對齊的存取只有 UBSan 在測試執行到的輸入上回報）、讀取未初始化的記憶體（CBMC 視為任意值，sanitizer 不偵測）、
strict aliasing、`restrict`，以及同一物件內的溢出。
