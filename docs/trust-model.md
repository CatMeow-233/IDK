# 信任模型（Trust Model）

> 程式碼是否正確，不能只由生成程式碼的 AI 自己判斷。

Lean C 把所有產物分成三類：

| 類別 | 例子 | 誰可以寫 | 如何保護 |
|---|---|---|---|
| **可信任**（trusted） | 已批准的 `spec.yaml`、CBMC harness、可信測試 driver、介面標頭 | 只有人類（審查後 `leanc spec approve`） | 語意雜湊 + 檔案 SHA-256 + HMAC 簽章；每次驗證前在快照上重新檢查 |
| **不受信任的候選**（untrusted） | AI 規格草案、AI harness 草案、AI 生成/修復的 C 原始碼 | LLM provider（經政策檢查後） | 只能寫入 `sources.editable`（修復時也包含 `lean.proofs`）；內容政策；沙箱執行 |
| **獨立裁判**（judges） | Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC；`llvm-dwarfdump`（讀出 clang 編譯出的記錄佈局，供 `cbmc` 關卡與 CBMC 的佈局比對） | — | Lean C 只解析其輸出，不採信 LLM 的任何「已正確」說法 |

## 批准紀錄

`leanc spec approve <spec> --by <name>` 會：

1. 以 pydantic 驗證規格（未知欄位、重複鍵、路徑穿越、editable/受保護重疊 → 拒絕）；
2. 計算規格的**語意雜湊**（正規化後的 JSON；註解/排版變更不影響，任何欄位變更都會改變）；
3. 計算每個受保護檔（harness、測試 driver、標頭）的 SHA-256；
4. 寫入 `.leanc/approvals/<spec_id>.json`（`current` + `history`），並以存放在**工作區外**的金鑰
   （`$LEANC_HOME/approval.key`；`LEANC_HOME` 預設為 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`；權限 0600）計算 HMAC-SHA256 簽章。

版本規則：內容與目前已批准內容不同時，`version` 必須嚴格遞增；相同內容可重複批准（冪等）。
`leanc spec status` 會顯示自上次批准以來的欄位層級差異。

### 審查畫面：已批准程式從可編輯程式碼取得的名稱

互動式 `leanc spec approve`（未加 `--yes`）在確認提示前顯示審查畫面；`leanc spec review <spec>` 顯示同一畫面但不批准任何東西
（列表完整或不適用時 exit 0，有已批准程式未能讀取時 exit 30）。畫面依連結層名稱（函式與物件的外部名稱；不含巨集、型別、檔案內區域名稱）依程式列出三類列：

* 已批准程式（harness、原生驅動程式）使用、連結進該程式的已批准檔案都沒有定義、也不是函式庫名稱的名稱：在該程式中只有可編輯程式碼（AI 撰寫的部分）能定義它們（依程式判斷，另一個已批准程式可能自己定義同一名稱）；
* 原生驅動程式只以非強定義形式定義的名稱（`nm -P` 類型不是強定義 `T`、`D`、`B`、`R`，不是區域字母 `a b d g n p r s t`，也不是未定義的 `U`、`w`、`v`；
  例如弱定義 `W`/`V`、common `C`/`c`、unique `u`、間接 `i`/`I`、絕對 `A`、未知字母）：連結時可編輯程式碼中的強定義可能取代驅動程式自己的定義（弱定義、common），也可能與之衝突；
* harness 在 harness 檔以外的檔案（通常是受保護標頭檔）中定義的外部名稱：可編輯程式碼也能編譯同一定義，CBMC 對兩者只保留一個本體，而本體中的 static 函式或巨集可能綁定到可編輯程式碼那一份。
  兩個定義位置相同，所以 cbmc 關卡的「harness 定義被遮蔽」檢查不會停止。

目標函式總是第一列。已批准程式從這些名稱得到的，就是或可能是可編輯程式碼定義的內容：harness 或驅動程式若拿目標函式與其中一個名稱比較，可能比較的是可編輯程式碼與可編輯程式碼。

* 只用於顯示：不阻止批准，不改變批准紀錄、帳本或 `spec approve` 的 JSON，也不改變任何驗證結果。
* 「完整」只表示每個指定的程式都已依這些規則讀取，不表示可編輯程式碼沒有其他途徑進入已批准程式（見下方限制）。
* 只讀已批准的內容：在暫存目錄（`/tmp/leanc-review-*`，結束後刪除）建立快照，只複製受保護檔；每個可編輯路徑（`sources.editable`、`lean.proofs`）放一個佔位檔，
  第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。Lean C 從不開啟或 stat 專案的可編輯檔，沙箱內的工具只看得到快照、系統目錄和工具自身所在的目錄，
  因此只要專案不在這些目錄之內，其內容、是否存在、類型和大小都不影響列表與執行時間。
  已批准程式若以 `#include` 包含可編輯檔（包括經由 `__has_include` 或包含搜尋順序），會在佔位檔上失敗，顯示為 `NOT READ`（includes the editable file ...）；
  內嵌組合語言中一般的組譯器 `.include` 也同樣失敗，但只是盡力而為：已批准程式中的內嵌組合語言仍可能不被發現地讀取檔案（`.incbin`、先以組譯器巨集重新定義 `.error` 再 `.include`）。
* harness 以 `cbmc --show-symbol-table` 讀取（harness 檔自身中的定義，包括暫定定義如 `int g;`，算作 harness 自己的定義，不列出；可編輯程式碼在另一位置定義該名稱時 cbmc 關卡為 `ERROR`），
  原生驅動程式以 `clang -c`（sanitizer 建置的選項）與 `nm -P` 讀取；只編譯與檢視，不執行專案的任何程式。函式庫名稱的分類與完整性關卡相同（`leanc/rules/c_symbols.py`），只是事實只來自已讀取的已批准程式。
* 不論 `spec.gates` 如何，每個指定的程式都會被讀取；`spec.gates` 中沒有關卡使用的程式（harness：cbmc；測試驅動程式：sanitizer；Lean 向量驅動程式：lean）為 `NOT READ` 時，原因會說明。
* 寫入佔位檔之後，快照中每個受保護檔的 SHA-256 必須等於畫面顯示的雜湊，否則所有程式為 `NOT READ`。
* 無法讀取的程式（工具缺失、工具失敗、逾時、輸出無法解析、檔案缺失、包含可編輯檔）顯示為 `NOT READ` 並附原因，絕不顯示為空列表。
* 每個工具步驟最多 30 秒，整個讀取最多 120 秒（與 `verification.timeout_s` 無關）；未能及時讀取的程式為 `NOT READ`，預算在收集函式庫名稱時用完則所有程式為 `NOT READ`。工具啟動前在 stderr 輸出一行說明上限。
* `spec approve --yes` 不執行任何工具，只多輸出一行，指向 `leanc spec review`。C++ 規格不計算。
* 限制：只有可編輯程式碼自己使用的名稱不列出；`compile.flags` 中指定的連結器輸入（`-T` 連結器腳本、`-L` 和 `-l` 函式庫）不會被讀取：列出的名稱在原生程式中可能來自這樣的函式庫，
  連結器腳本也可以把驅動程式強定義的名稱綁定到另一個定義；明確 COMDAT 群組（組合語言 `.section` 加 `comdat`）中的驅動程式定義讀作強定義，不會列出，儘管同一群組中的可編輯定義可以取代它；
  沒有可用的沙箱（無 bwrap）時，已批准檔案若包含快照之外的路徑（例如指向專案的絕對路徑），會從那裡讀取，該檔案宣告的名稱算作函式庫名稱；函式庫名稱依 Lean C 固定的清單分類；
  Mach-O 目的檔的弱定義與 common 定義依同樣規則從 `nm -m` 文字讀取，未在 macOS 上測試；讀取期間若訊號終止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*`。
* 關卡不會阻止上述情形：已批准的 harness 或驅動程式從可編輯程式碼取得對照內容（只使用的名稱、被取代的弱定義或 common 定義、被包含的可編輯檔、受保護標頭檔中的定義、
  `compile.flags` 的連結器輸入、讀取檔案的內嵌組合語言）時，專案仍可能在目標函式錯誤的情況下得到 `VERIFIED_BOUNDED`；批准前須由人判斷。

## 驗證前檢查（每次 verify）

`check_approval` 在 **快照** 上檢查，任何一項失敗即 `SPEC_UNAPPROVED`：

* 有批准紀錄、`spec_id` 與 `version` 相符；
* 規格語意雜湊相符（規格被改 → 失效）；
* 受保護檔集合相同且每個檔案雜湊相符（harness/測試/標頭被改 → 失效）；
* 簽章金鑰存在、`key_id` 相符、HMAC 驗證通過（偽造或竄改紀錄 → 失效）。

## 為什麼修復代理無法「作弊」

| 作弊手法 | 防線 |
|---|---|
| 修改 harness / 測試 / 標頭 / 規格 / 批准紀錄 | 修復政策 `PATH_NOT_EDITABLE`（只允許 `sources.editable` 與 `lean.proofs`）；即使繞過，雜湊與簽章檢查也會使結果變成 `SPEC_UNAPPROVED` |
| 刪除失敗的 assert | harness 受保護；原始碼中 `assert(` 數量減少 → `ASSERT_REMOVED` |
| 在原始碼加 `__CPROVER_assume` / `LEANC_ASSUME` / `__builtin_assume` / `__builtin_unreachable` | `CPROVER_BUILTIN` / `ASSUMPTION_INJECTION` |
| 降低驗證強度（關閉 `--signed-overflow-check`、縮小 unwind、縮小輸入範圍） | 檢查類別、unwind、輸入限制都在已批准規格/harness 中；`MANDATORY_CHECKS` 不能被規格關閉；修復代理只能改原始碼 |
| 讓 harness 變成 vacuous（例如讓函式 `exit(0)` / `abort()` 或無窮迴圈） | 完整性關卡拒絕 `exit`/`_exit`/`abort`/`atexit`… 匯入（CBMC 把它們建模為 `assume(false)`，會悄悄刪掉輸入）；探針以 CBMC property 為單位計算，任何一個不可達 → `UNKNOWN`；無窮迴圈 → unwinding assertion 失敗 → `UNKNOWN`；都不算改善 |
| 覆寫 harness 依賴的符號（`__assert_fail` 讓所有 assert 消失、`nondet_*` 縮小輸入空間、`main`、libc 函式） | 完整性關卡：可編輯程式碼的外部定義必須是目標函式，或受保護標頭檔在檔案作用域以外部連結宣告的函式或物件；巨集、`static` 與 `static inline` 輔助函式、結構成員和參數都不算。它絕不能是函式庫名稱，目標函式也不例外（受信任的程式碼會依名稱呼叫函式庫函式：CBMC 的 `exp2` 模型呼叫 `pow`，`copysign` 模型呼叫 `fabs`，glibc 標頭在 harness 定義 `__OPTIMIZE__` 時提供的 inline `atof` 呼叫 `strtod`；名為這些名稱的目標函式會在 harness 的 oracle 內部執行。修正是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名並重新核准）：Lean C 的 C 函式庫清單、ISO C17 函式庫名稱、CBMC 5.95.1 有模型的函式及其模型內部定義並呼叫的 `pthread_mutex_cleanup`、`pthread_rwlock_cleanup`、harness、測試驅動程式或可編輯單元的系統標頭宣告的名稱（語言標準與 CBMC 的 gnu 模式）、clang 認得的 C 函式庫內建函式（在該單元中，以及不論 `compile.flags`，在 gnu 模式下對受保護標頭檔宣告的每個名稱），以及 glibc 2.39 標頭宣告或 `libc.so.6`、`libm.so.6`、`libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱的固定清單（`leanc/rules/glibc_names.py`；clang 與 gcc 在 `_GNU_SOURCE` 下的檢視，加上 clang 在 C11 之前的 X/Open 模式，再加上匯出檢視）。受保護標頭檔宣告的保留名稱永遠不是專案 API：可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`，但受保護標頭檔自己的巨集或 `static inline` 輔助函式仍可呼叫它；經由這種巨集或輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），以及只因受保護標頭檔宣告而成為專案 API 的匯入，在沒有其他可編輯檔案定義它時，必須由 spec 指定的每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義，即使 `gates` 不含建置該驅動程式的關卡（完整性關卡以 sanitizer 建置的編譯選項加 `-c` 編譯驅動程式並以 `nm -P` 讀取其外部定義），否則為 `DANGEROUS_IMPORT`，因為原生程式會從系統函式庫取得該名稱。保留名稱、`nondet_*`、`main` 和弱符號一律拒絕。信任規則：受保護標頭檔中的檔案作用域外部宣告允許可編輯程式碼定義並呼叫該名稱，除非 Lean C 把它辨識為函式庫名稱；沒有任何檔案包含的其他函式庫的函式（即使 `compile.flags` 以 `-l` 連結該函式庫）不會被辨識，不在固定標頭清單中的標頭與特性巨集之後的宣告（例如 `_REGEX_RE_COMP` 下的 `re_comp`、`re_exec`，兩者現在經由匯出檢視在清單中）也不掃描（實測：受保護標頭檔宣告 zlib 的 `crc32` 原型、harness 以它為 oracle、可編輯程式碼以與目標相同的錯誤定義它，結果為 `VERIFIED_BOUNDED`，main 亦同）。CBMC 關卡：若可編輯程式碼在不同檔案和行定義了驗證 harness 也定義的函式或物件，關卡為 `ERROR`，執行以 `TOOL_ERROR`（結束碼 30）結束，因為 CBMC 會默默只保留一個本體 |
| 讓不同工具看到不同程式（`#ifdef __clang__`、`__OPTIMIZE__`、`__CPROVER__`、`LEANC_VACUITY_CHECK`、`NDEBUG`） | 完整性關卡拒絕在前處理指令中使用保留識別字/工具巨集 |
| 用 CBMC 會無聲丟棄的字當名稱（欄位 `long __w64;`、`long _cdecl;`，或 harness 裡的 `typedef size_t __CPROVER_thread_local;`），讓 CBMC 分析的結構大小或輸入型別與 clang 編譯出的程式不同 | cbmc 關卡在 CBMC 分析任何東西之前，在每個單元（各可編輯原始檔與 harness，連同含入的標頭檔，含 vacuity 文字）的 `cbmc --preprocess` 輸出中按完整識別字尋找這 9 個字（讀字元而不是 C 語彙單元，不略過字串常值與指令行；只接受緊接在 `__attribute__((` 或 `__attribute((` 的 `((` 之後、或該清單中逗號之後當屬性名稱、在清單中之前只有名稱、數字、逗號、圓括號、`*`、`+`、`-` 和空白（空格、tab、換行）、且該 `__attribute__` 所在行之前沒有 `#` 的 `__aligned__`；已核准檔案中的三字元組或 `#pragma` 行裡的巨集會讓 clang 與 CBMC 讀到不同的文字，CBMC 對部分對齊要求的讀法也與 clang 不同（例如結構成員上參數是運算式的對齊屬性會被忽略），這些本規則都偵測不到）；命中 → `cbmc-silent-word` 診斷，`ERROR`（`TOOL_ERROR`） |
| 以巨集組出 `_Pragma(CPROVER check disable ...)` 關閉檢查、`#line`/linemarker 偽裝成系統標頭以隱藏分析器警告、`__VERIFIER_assume` | 完整性關卡（前處理後掃描 + 指令規則） |
| 在受保護標頭檔或 harness 中寫 `#pragma CPROVER check push` 與 `#pragma CPROVER check disable "bounds"`，讓 CBMC 對其後的程式碼關閉檢查 | cbmc 關卡在任何 CBMC 執行前，在每個單元（各可編輯原始檔與 harness，含 vacuity 文字）的 `cbmc --preprocess` 輸出中尋找 `#pragma CPROVER`（含 CBMC 接受的空白寫法、行中位置、被忽略屬性內的引號之間；不略過字串常值）；命中 → `cprover-pragma` 診斷，`ERROR`（`TOOL_ERROR`） |
| 利用 CBMC 與 clang 對 struct/union 佈局的差異，讓 `sizeof`、`offsetof`、`_Alignof` 在兩邊不同（已測得：struct 內含 14 位元組陣列與 `unsigned int` 的 union、`unsigned char` 位元欄位、不帶參數的對齊屬性、`_Alignas(型別)`、空堆疊上的 `#pragma pack(pop)`、`-fpack-struct` 等 CBMC 不套用的旗標） | `cbmc` 關卡在 verify 之後逐一比對每個可編輯單元：clang 的除錯資訊（`llvm-dwarfdump`）與 `cbmc --show-symbol-table` 中，專案宣告的每個記錄的大小、成員位移、位元欄位位置必須相同；對齊以附加在兩邊前處理文字末尾的探針結構比較（專案在檔案作用域宣告的 struct/union/enum 標籤與完整物件型別的 typedef，以及名稱出現在專案文字中的系統記錄）。兩個工具對某個標籤各只有一個記錄時只按標籤配對（不看位置）；同一標籤有多個記錄（區塊作用域）時按定義所在的行配對，無名記錄按定義所在的行（該行上兩個工具各只有一個無名記錄，或各只有一個同種類、同成員名稱的無名記錄）、兩個工具都列出的 typedef 名稱或「是另一個記錄的按值成員」配對，其餘情況必須與 CBMC 中同種類、同成員名稱的每個無名記錄一致（CBMC 把成員相同的無名記錄合併為一個）；絕不以「第一個佈局相符者」配對，否則兩個互換的分歧佈局會互相抵銷。這種配對只有在除錯資訊列出單元定義的每個記錄時才可靠：clang 不為定義在運算式內（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、轉型、複合字面值）、參數列內或它不產生程式碼的函式（未被呼叫的 `static`/`inline` 函式）內的記錄寫除錯條目；記錄位於運算式或轉型內、或位於只在死碼中被呼叫（`if (0)`）的 `static` 函式內時，CBMC 會列出它（已測得），於是同標籤、或同一行上成員名稱相同的另一個記錄會被拿來代替它比較；因此另有一次 clang 編譯（選項相同，另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`）印出 clang 完成定義的每個記錄，該清單與第一次編譯的除錯資訊必須一對一列出相同的記錄。這兩個選項會改變 clang 的佈局（記錄在右大括號處就被佈局，寫在大括號之後的屬性尚未套用：尾置 `packed` 的 struct 由 5 位元組變為 8），所以清單出自獨立的編譯，只讀名稱、種類與行號，不讀大小。任何差異、佈局清單與除錯資訊不一致（定義在運算式內、參數列內或未被呼叫的 `static`/`inline` 函式內的 struct/union，系統標頭檔也算：包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的單元無法通過，包含 `<immintrin.h>` 的單元有無本步驟都是 `INCONCLUSIVE`；`-fblocks` 下的區塊指標型別同樣維持 `INCONCLUSIVE`）、列出記錄的那次編譯失敗（常數運算式依賴寫在右大括號之後的屬性：對尾置 `packed` 的 struct 寫 `_Static_assert(sizeof(...) == 5, ...)`）、單元文字寫出 clang 自己宣告的記錄標籤（`__va_list_tag`、`__NSConstantString_tag`：清單無法分辨程式以這種標籤定義的記錄）、只有一個工具列出的專案記錄、無法歸屬到單一 CBMC 記錄的記錄、探針無法拼寫的專案型別名稱（含 `$` 或非 ASCII 字母）或 CBMC 文字中沒有的專案型別名稱、除錯資訊中的 `_Atomic` struct/union/複數型別（clang 會填充，除錯資訊不記載填充後的大小）、不是 64 位元 x86-64 ELF 的目的檔（`-m32`、`-m16`：由 `llvm-dwarfdump` 印出的物件格式與位址大小判定，不看記錄清單，因為原始碼中的字串可以在清單裡多寫出條目）、無法安全讀取的除錯資訊都是 `ERROR`（`TOOL_ERROR`）。限制：不比對 harness 單元；不比對對變數要求的對齊（物件的 `__alignof__`，語料 `gaps/l8_aligned_variable` 仍為 `VERIFIED_BOUNDED`）；不比對在專案檔案中沒有檔案作用域名稱的型別（`va_list` 在 clang 為 24 位元組、在 CBMC 為 8 位元組；`_Complex double` 與向量型別的對齊不同；`long double` 兩邊大小相同但格式不同；只出現在運算式內、只被測量大小的物件中、或只作為宣告但未定義的函式回傳型別（`sizeof(mk())`）的 `_Atomic` struct 型別不會留在除錯資訊中，3 位元組 struct 的 `sizeof(_Atomic struct s)` 在 clang 為 4、在 CBMC 為 3；區塊作用域記錄與沒有 typedef 名稱的無名記錄只比對大小與成員，不比對對齊；語料 `gaps/l9_va_list_size`、`gaps/l10_complex_alignment` 仍為 `VERIFIED_BOUNDED`）；不比對被 `compile.flags` 項目改變大小、且沒有任何被比較的記錄或 typedef 帶有的型別（CBMC 不會收到這類選項：`-fshort-wchar` 下 `sizeof(wchar_t)` 為 2 與 4，`-mlong-double-64` 下 `sizeof(long double)` 為 8 與 16；這樣的程式有無本步驟都是 `VERIFIED_BOUNDED`）；配對假設兩個工具讀到相同的宣告（受保護標頭檔讓 CBMC 在某個 clang 記錄的同一行多讀到一個無名記錄時，會拿它代替比較，已測得本步驟通過；見受保護標頭檔的限制）；只比對大小、位移與對齊；`wp` 與 `lean` 關卡不做這項比對；只在 Linux x86-64 上測量過。這個步驟只會拿掉「通過」：佈局有問題而關卡原本會通過時為 `ERROR`（本步驟的工具執行逾時則為 `TIMEOUT`）；同一次執行中 CBMC 找到的反例照常回報，其他原因造成的 `INCONCLUSIVE` 維持不變，佈局問題記在 `details["record_layout_problem"]`（佈局有差異時，該反例是按 CBMC 的佈局算出的，與沒有本步驟時相同） |
| 在建構子中 `atexit(_exit(0))` 偽造測試結果 / 躲過 LSan | 拒絕 `.init_array`/`.ctors` 與 `atexit`/`_exit` 匯入；未通過則不執行測試 |
| 測試程式在執行中竄改快照中的 harness | 沙箱只給測試程式自己的目錄（唯讀）與空白案例目錄；批准在每個形式化關卡（cbmc、wp、lean）前與結束時於快照上再檢查 |
| 把批准紀錄回滾到被取代的舊版本 | `$LEANC_HOME` 中的簽章帳本記錄每個專案+規格已批准的最高版本 |
| 吞掉錯誤 / 固定回傳值 | harness 的後置條件 assert（例如 `*out == arr[idx]`）+ `TRIVIALIZED_TARGET` 啟發式 |
| 關閉警告 / sanitizer | `WARNING_SUPPRESSION`（`#pragma clang diagnostic`）、`SANITIZER_SUPPRESSION`（`no_sanitize`） |
| 嘗試存取主機 / 網路 | `DANGEROUS_CALL`（system/popen/exec/fork/socket/...）+ 沙箱（無網路、唯讀系統目錄、uid nobody） |
| `#include "/etc/shadow"` 洩漏資料 | `INCLUDE_ESCAPE`；沙箱啟用時（`sandbox: none` 會連同工具一起關閉）編譯器/CBMC 也在沙箱中執行，除唯讀的系統目錄（`/usr` 等）外只看得到明確綁定的路徑：快照、leanc include 目錄、工具自己的安裝目錄、`build/` 與 `raw/` |
| 反覆提交同一個補丁 | 候選雜湊去重（cycle detection），不重新驗證、計入回合 |
| 讓結果變成 UNKNOWN/TIMEOUT 以「消除」反例 | `is_improvement` 規則：不確定結果不算改善，會被還原（例外：沒有形式化關卡時全部必要關卡通過；證明修復中未證明目標嚴格減少且沒有新增） |

## V2：契約、模型與證明的信任邊界

| 產物 | 信任 | 規則 |
|---|---|---|
| ACSL 契約（受保護標頭中目標函式原型前） | 可信（批准、雜湊鎖定） | WP 只對它證明；可編輯檔中目標函式的任何契約都被拒絕（Frama-C 會合併契約，`requires \false` 會讓一切 vacuous） |
| 可編輯 C 中的 ACSL | 不受信任 | 只允許 loop invariant/assigns/variant、assert/check、static helper 契約、非遞迴有本體的 predicate/logic、lemma；`admit`、`axiom`、`ghost`、`inductive`、巨集展開技巧一律拒絕 |
| Lean 模型與定理敘述 | 可信（批准、雜湊鎖定） | 由可信 checker 確認證明常數的型別**正好**是批准的敘述；checker 原始碼只 import `Lean`、以 `lean --run` 執行，規格與證明模組由 `importModules` 當資料載入（不執行初始化程式、不載入擴充），因此證明檔定義的名稱不能改變 checker 的意義；收集公理時走訪同名常數在每個已載入模組中的副本（`importModules` 對重複的定理只保留一份本體）；編譯後模組中若有常數的儲存名稱與其內容所載名稱不一致，或同一名稱在同一模組內儲存兩次，所有定理都不算已證明；checker 的輸入由 gate 寫入的 JSON 請求檔傳入，panic 視為 ERROR |
| Lean 證明 | 不受信任（AI 撰寫） | kernel 檢查 + `leanchecker` replay；只接受 `propext`/`Classical.choice`/`Quot.sound`；禁止 `sorry`、`axiom`、`unsafe`、`native_decide`、`set_option`（少數除外）、metaprogramming、新 instance/notation/macro；在沙箱中編譯（Lean 編譯期可以執行程式碼） |
| C++ 原始碼 | 不受信任 | C++ 完整性規則：禁止例外、RTTI、coroutine、全域建構子、`[[noreturn]]`、取代 `operator new/delete`、寫入 `std`、`#include` 前的 `#define`；外部符號必須由受保護標頭宣告 |

## AI 生成的規格與 harness

`leanc spec draft` 產出的檔案一律寫在 `drafts/<id>/`，並標記 `provenance.origin: ai-draft` 與
「UNTRUSTED」檔頭；它們在人工審查並批准之前**不會**被任何驗證採用。批准 AI 草案時，
互動式確認會明確警告。系統不會自動批准任何東西；`scripts/run_experiments.py` 與測試會用
暫時的 `LEANC_HOME` 扮演審查者，批准的是人工撰寫的範例。

## 規格 → 證明義務

YAML 中的自然語言前置/後置條件本身**不會**被 CBMC 證明。轉換機制是：

* 前置條件 → harness 中的 `LEANC_ASSUME(...)`（CBMC `__CPROVER_assume`）；
* 後置條件、frame 條件、回傳狀態 → harness 中的 `assert(...)`；
* 安全性質 → CBMC 檢查類別（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`…）+ sanitizer；
* 輸入範圍 → harness 中的 assume（`verification.input_bounds` 只是給人看的紀錄，會寫進報告的範圍說明）。

因此審查 harness 是批准流程中最重要的一步：它就是形式化規格。
