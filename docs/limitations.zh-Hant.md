# 限制

[README](../README.zh-Hant.md) · [English](limitations.md) · [简体中文](limitations.zh-Hans.md) · **繁體中文**

本頁列出 Lean C 的已知缺口：結果不涵蓋什麼、工具看不到什麼，以及哪些正確的程式會被拒絕。依賴某個結果之前請先讀第一節；其餘各節供查閱。只屬於某條規則的缺口，寫在該關卡的頁面上。

目錄：

- [結果涵蓋什麼](#結果涵蓋什麼)
- [CBMC](#cbmc)
- [`inductive` 關卡](#inductive-關卡)
- [Frama-C/WP](#frama-cwp)
- [標頭檔、巨集與編譯器選項](#標頭檔巨集與編譯器選項)
- [函式與物件的名稱](#函式與物件的名稱)
- [大小、時間與無法建置的驅動程式](#大小時間與無法建置的驅動程式)

## 結果涵蓋什麼

- `VERIFIED_BOUNDED` 受限於已批准的 harness；harness 是否忠實表達需求，仍需由人判斷；`leanc spec strength` 給出它會放行的例子，但不能證明它足夠強。報告把 harness 的 `LEANC_ASSUME` 列為涵蓋狀態的上界，另外列出受保護標頭檔帶進可編輯原始檔的假設，並只把 `verification.input_bounds` 當作文件原樣寫出：沒有工具拿它與 harness 比對。可編輯原始檔定義非 const 的靜態儲存期物件或使用 `errno` 時，報告會列出它們：結果只涵蓋 harness 所做的呼叫順序，從這些物件的初始值開始。

- 已批准的 harness 或測試驅動程式可以從可編輯程式碼取得它用來對照的內容，而沒有關卡會阻止，如果它只使用某個由可編輯程式碼定義的名稱（`crc32` 的情形）。這樣的專案可能在目標函式錯誤時仍得到 `VERIFIED_BOUNDED`。`leanc spec review` 會列出這些名稱；批准前須由人判斷。inductive harness 也可能如此，而審查對它什麼都不列，因為從不讀取該 harness：inductive harness 透過只有可編輯程式碼定義的函式來斷言的專案，實測得到 `VERIFIED_INDUCTIVE`，這時檢查是拿可編輯程式碼對照可編輯程式碼。對 `#include` 可編輯原始檔，以及 harness 翻譯單元與可編輯單元共有的定義（不論其含義），`inductive` 關卡以 `ERROR` 停止。

- 已批准程式從可編輯程式碼取得的名稱列表（`spec review`、互動式 `spec approve`）只涵蓋連結層名稱，不包含只有可編輯程式碼自己使用的名稱。每個指定的程式都已依其規則讀取時列表即為完整；它並不顯示可編輯程式碼進入已批准程式的所有途徑。inductive harness 從不被讀取，所以有 `inductive` 區段的 spec 的列表永遠不完整，而只有 inductive harness 從可編輯程式碼取得的名稱不會列出。`compile.flags` 中指定的連結器輸入（`-T` 連結器腳本、`-L` 和 `-l` 函式庫）不會被讀取：若可編輯程式碼沒有定義某個列出的名稱，它可能來自這樣的函式庫，而連結器腳本可以把驅動程式強定義的名稱綁定到另一個定義。

  已批准程式中讀取檔案的內嵌組合語言（`.incbin`、先以組譯器巨集重新定義 `.error` 再 `.include`）不會被這個列表發現；關卡會拒絕這樣的驅動程式。明確 COMDAT 群組中的驅動程式定義讀作強定義，不會列出，儘管同一群組中的可編輯定義可以取代它。沒有可用的沙箱（無 bwrap）時，已批准檔案若包含暫存副本之外的路徑（例如指向專案的絕對路徑），會從那裡讀取，該檔案宣告的名稱算作函式庫名稱。函式庫名稱依 Lean C 固定的清單分類。Mach-O 目的檔：弱定義和 common 定義依同樣規則從 `nm -m` 文字讀取；這一點未在 macOS 上測試。讀取期間若有訊號終止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*` 目錄。

- sanitizer 只涵蓋可信測試實際執行到的路徑。除此之外編譯器是受信任的：每個形式化結果都是關於 C 原始碼的，只有測試案例、Lean 測試向量、原生重放的輸入，以及一律不帶最佳化的原生執行（WP）執行編譯後的程式碼。只對少數其他輸入出錯的編譯不會被發現（語料 `gaps/nb6_places_beside_the_end_of_a_table`：clang 18.1.3 在 `-O2`，2^32 個鍵中有 63 個出錯，有無 sanitizer 都一樣）；需要 inductive harness 中靜態儲存期物件的某個起始值才出錯的也不會被發現，因為重放無法設定它（`gaps/nb10_size_in_a_static_row`；`main` 內的物件會得到它的值）；只有輸入太大、無法為這次執行保存時才出現的錯誤也不會被發現（`gaps/nb14_size_beside_a_large_page`）。

- 未對齊的存取（`*(const int *)(buf + 1)`）是未定義行為，`cbmc` 與 `inductive` 關卡不會回報它：只有 UBSan 會，而且只在測試執行到的輸入上。需要對齊的向量載入目前會被拒絕，但只是記錄佈局步驟的副作用。讀取未初始化的記憶體，CBMC（該值是任意值，讀取本身不算違反）、sanitizer（ASan、UBSan、LSan）和 WP 都不回報；靜態分析器只找得到其中一部分。以下情況也沒有任何關卡回報：在比較中使用已釋放指標的值、傳入的元素少於 `int a[static 4]` 所要求的數量、所有編譯器都同樣摺疊的常數溢位（`case` 標籤），以及沒有 `va_end` 的 `va_start`。

- C++20 沒有形式化關卡（CBMC 無法解析現代 C++，ESBMC 尚未整合），因此 C++ 的最佳結果是 `UNKNOWN`。
- Lean 證明的是模型，它與 C 程式碼之間只透過差分測試向量連結。
- bubblewrap 不是虛擬機；高風險工作請在獨立的容器或 VM 中執行。

- 修復政策是縱深防禦（文字規則）；真正的防線是受保護的 harness 加上獨立驗證器。

## CBMC

- CBMC 不對無函式本體的函式（如 SIMD intrinsic）建模，也無法套用部分參數（如 `-ffast-math`、`-O2`、`-m*`）：前者使結果不確定，後者除非證明不改變所檢查的程式（見[上文 `compile.flags`](gate-integrity.zh-Hant.md#compileflags)），否則也是如此。在 `-O1` 以上，CBMC 不檢查的未定義行為（嚴格別名、`restrict`、錯誤的 `const`、`pure` 或 `nonnull` 屬性）仍可能使建置結果的行為與 `VERIFIED_BOUNDED` 的程式不同。CBMC 5.95.1 越過 `__builtin_unreachable()` 繼續執行而不檢查：完整性關卡拒絕可編輯程式碼使用它，但受保護標頭檔或 harness 中的 `__builtin_unreachable()` 被執行到時沒有規則回報；只有原生重放的輸入執行到它時，關卡才不會通過。

  WP 在 Frama-C 的模型下證明程式碼：Frama-C 未套用的有語意影響的 `compile.flags` 項（如 `-funsigned-char`、`-O2`、`-fwrapv`、`-D`）會使結果無法成為 `PROVED`，因此這樣的規格最多是 `UNKNOWN`。預設 `char` 未知是否有號的建置目標（如 aarch64，也包括 `char` 實為有號的 arm64 Apple 目標）需要明確的 `-fsigned-char` 才能得到 `PROVED`。與建置目標比較的只有 `char` 有號性：與 Frama-C `x86_64` machdep 的其他機器模型差異（型別大小、`long double`、對齊）不檢查。`language.standard` 只揭露、不檢查：Frama-C 以 C11 解析，那裡的其他標準不阻止 `PROVED`。
- 使用 `long double` 或 `_Complex` 的可編輯程式碼在含 `cbmc` 或 `wp` 的規格中得不到已驗證的結果，使用它們的受保護標頭檔或 harness 也一樣：CBMC 5.95.1 對兩者的計算都與編譯器不同（見「[兩個前端讀法不同的字](gate-integrity.zh-Hant.md#兩個前端讀法不同的字)」一列）。系統標頭檔中行內函式的函式本體不尋找這些型別。帶識別字的 `#pragma pack(push, name, N)` 被 gcc 與 clang 採用、被 CBMC 5.95.1 忽略，結構佈局因此不同。可編輯原始檔及其標頭檔中的情形由記錄佈局比較拒絕；只有 harness 宣告的記錄不比較。
- 對 CBMC 而言每次配置都得到新位址：`realloc` 變大的區塊一定會搬移，`free` 之後的位址也不會再被使用。處理另一種情形的程式碼（`if (grown == old)`）不會被探索。初始值把記錄的填充位元組設為零，指定則複製它們；建置不規定它們的值。以 `char` 指標讀取它們，或以指向第一個成員的指標呼叫 `memcmp`，可能以 `VERIFIED_BOUNDED` 結束卻是錯的；只有對記錄本身的 `memcmp` 會被拒絕。沒有函式開啟過的 `FILE` 物件對 `fputs` 與 `fprintf` 也算是串流。沒有規則偵測這些；原生重放的輸入用到這種串流時會拒絕。
- CBMC 把指標記為物件與其中的位置，所以只覆蓋指標部分位元組的寫入，在 CBMC 中的意義與編譯結果不同。Lean C 會尋找在這種寫入之後讀取的指標（見[空指標檢查之後的指標](gate-cbmc-c-code.zh-Hant.md#空指標檢查之後的指標cbmc)）。由程式計算出的兩半，或由呼叫以數的形式傳遞的兩半，算作完整的指標；`inductive` 關卡的 harness 沒有自己的這種執行。
- CBMC 會略去組合語言敘述的作用。因此，受保護標頭檔或 harness 中會執行到的組合語言敘述以 `UNKNOWN` 結束，即使它是正確的（見「[CBMC 漏掉的檢查](gate-cbmc.zh-Hant.md#cbmc-漏掉的檢查)」一列）；在它之後找到的反例仍會回報，雖然計算時沒有該敘述的作用。可編輯程式碼不得使用組合語言。`wp` 關卡沒有這項檢查：假設會列出每個組合語言敘述的位置。
- Lean C 以 C 的預設提升把可變參數函式的引數交給 CBMC，並在每個 `va_arg` 處檢查呼叫者是否以該型別傳入：CBMC 5.95.1 兩者都不做，所以 `va_arg(list, float)` 在它看來正確（沒有任何編譯結果會這樣讀到該數），而正確的 `(float)va_arg(list, double)` 卻被回報。不回報：大小相同、且編譯結果以相同暫存器傳遞的另一型別（`int` 讀成 `unsigned`、`long` 讀成指標、一個不含浮點數的 struct 讀成另一個）。`va_list` 交給可能讀取它的函式之後再次使用時為 `UNKNOWN`，因為編譯結果中該清單已經前進，CBMC 中沒有：請改為交出以 `va_copy()` 製作的副本。函式持有清單期間，該清單以另一個名稱（指標、第二個參數）改變時也一樣。同樣為 `UNKNOWN` 的還有：在參數清單之後傳遞同時含有浮點數與其他成員的 struct 或沒有名稱的型別（請傳遞指標），以及把 `va_list` 當作普通指標使用。
- `INFINITY`、`HUGE_VAL`、`NAN` 與 `nan("")` 在 CBMC 讀取的文字中具有編譯結果的位元；`nan("1")` 為 `UNKNOWN`。程式計算出的 NaN，或在執行時由 `float` 轉換為 `double` 的 NaN，其正負號與低位元可能與編譯結果不同；只有讀取其位元組或正負號（`signbit`、`copysign`、印出的 `-nan`）的程式才看得到，Lean C 不回報。使用選用的 `nan` 檢查時，CBMC 5.95.1 也會回報 `x / INFINITY`，儘管結果是 0。

- 檢查可編輯程式碼是否定義了 harness 定義的 CBMC 檢查只涵蓋 verify 單元（vacuity 單元是同樣的可編輯程式碼）。定義在同一檔案同一行的成對定義（例如同一段受保護標頭檔文字）依含義比較（見上文「[共用定義](gate-cbmc.zh-Hant.md#共用定義cbmcc)」）。未比較的情形：只有原生驅動程式呼叫、位於 harness 未引入的受保護標頭檔中的 `inline` 函式，且引入它的檔案所定義的型別會改變其含義。不會被發現的情形：可編輯程式碼經由型別轉換寫入已批准的 `const` 物件。這是未定義行為，CBMC 執行該寫入而不回報，測試只有在實際執行該寫入時才會顯示出來。

## `inductive` 關卡

- `VERIFIED_INDUCTIVE` 相對於照原樣撰寫的受保護 inductive harness：它涵蓋其 `main()` 每條路徑最多一次 claimed 呼叫的執行，且只針對強制檢查類別與 harness 斷言。harness 的 `LEANC_ASSUME` 是涵蓋狀態的上界；宣告的初始值、最後一個 `LEANC_ASSUME` 之前或第一次 claimed 呼叫之後的寫入、包住斷言的分支以及 helper 函式會進一步縮小它們，且不回報。斷言弱，結論就弱：`examples/inductive_sponge` 只斷言 `rc == SPONGE_OK` 與 `s->fill < SPONGE_RATE`，所以默默只吸收長輸入一部分的程式碼在那裡不會被發現。
- `inductive` 關卡的已知缺口：離開成員陣列但仍在同一物件內的存取，如果程式經由存在記憶體、整數、靜態變數或位址被取用的變數中的指標，經由轉成 struct 指標（或同一變數的另一個值如此轉換）的指標，經由函式指標或可變引數傳遞的指標，或在含複合字面值的運算式中讀寫元素，就不會被回報；經由函式指標呼叫的函式庫函式，以及經由程式當作數字改動（在 union 中）的指標的函式庫呼叫也一樣；經由存在記憶體中的指標呼叫 `strcat` 與 `strncat` 以外的函式庫函式時，若程式把它當作 struct 指標讀取，或也存有一個由別的東西（整個 struct 的位元組、union 的另一個成員）做出、指向同一陣列的指標，或呼叫由陣列的末端開始而另一個存起來的指標也指向該處，也不會被回報；由表格的一列走到另一列、經指標到達、長度為 `[]`、`[0]` 或 `[1]` 的 struct 最後一個陣列的末端、離開不是陣列的成員的存取（`memcpy(&p->count, s, 8)`）也一樣（有界的 `cbmc` 關卡有同樣的缺口；`s.a[i]`、`p->a[i]`、`*(p->a + i)`、`q = p->a; q[i]` 與函式庫呼叫會被檢查，經由參數或函式傳回值也一樣）。

  呼叫含迴圈的 CBMC 函式庫模型（`strlen`、`strcmp`、`strncmp`、`strcasecmp`、`strncasecmp`、`strcpy`、`strncpy`、`strcat`、`strncat`、`strchr`、`strrchr`）會使迴圈契約的寫入集檢查失敗，因此這樣的程式碼永遠無法通過該關卡（不完備，但永遠不是錯誤的通過）。
- `inductive` 關卡的修復規則（`CONTRACTS_ONLY_ROUND`、`INDUCTIVE_CODE_EDIT`）只限制修復代理：人寫的、在大尺寸下放棄正確性的程式碼，在弱 harness 下仍可能得到 `VERIFIED_INDUCTIVE`；而使該關卡通過的正確程式碼修正必須由人來套用。

## Frama-C/WP

- `PROVED` 只相對於已批准的 ACSL 契約成立，且以 WP 的記憶體與機器模型為前提。`assumptions` 列出 Frama-C 性質報告中未經證明就採用的內容：受保護標頭裡的每個公理列出名稱，每條 admit 子句與沒有函式本體的函式的每條契約子句完整列出，另外列出它們匯入的每個 Why3 模組的名稱（`import why3: ...`；該報告不含這些模組的公理），以及所有內嵌組合語言的位置（Frama-C 認為它只改變其列出的輸出，即使帶有 `"memory"` clobber）；來自 Frama-C 自己標頭的只列函式名稱與公理數量（全部內容在 `wp` 階段的 `details.assumed_properties`）。在這份清單之前，先寫明 Lean C 自己對 WP 的更正所 admit 的唯一一條子句（被取位址的區域變數在呼叫之前不是物件）。沒有時寫明 `none`，無法列出時也會說明；判定不受影響。

  受保護標頭中的遞迴邏輯定義與 inductive 述詞不在該報告中。在那裡宣告、但既沒有定義也沒有 `reads` 子句的述詞或邏輯函式也不在其中：WP 認為它與指標參數所指的記憶體無關，因此前置條件 `sorted(a, n)` 在函式寫入 `a` 之後仍被當成成立。Frama-C 對這種宣告給出警告時，關卡會拒絕證明，但它並不是對每一個都警告。`assumptions` 也會重複 Frama-C 沒有使證明作廢的警告，相同文字只列一次並附上它指出的每一行，並寫明 WP 從不證明的子句（`\from`、`allocates`、`frees`、不變量）。

- WP（Frama-C）以自帶的 C 函式庫標頭檔取代 clang 編譯的系統標頭檔，而函式庫巨集展開成的內容與函式庫所宣告的型別都不參與比較，專案寫到的列舉常數與列舉型別除外。兩邊都定義的約 2,250 個整數常數中，有 38 個在 Frama-C 33.0 的標頭檔與 glibc 2.39 中的值不同，例如 `SOMAXCONN`（128 與 4096）、`NGROUPS_MAX`（8 與 65536）、`IOV_MAX`（255 與 1024）、`LOGIN_NAME_MAX`（8 與 256）、`CRNCYSTR`（262144 與 262159）、`IEXTEN`，以及 `RLIMIT_*`、`RTLD_*` 與 `NL_*` 名稱。索引取決於其中之一的程式，可能在原生執行時越界寫入卻仍為 `PROVED`（以 `SOMAXCONN` 測得）。兩邊都宣告的 170 個型別名稱中，有 13 個整數型別的寬度或有無號不同：`clock_t`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`blksize_t`、`suseconds_t`、`key_t`、`char32_t`、`fexcept_t`、`regoff_t`、`reg_errcode_t` 與 `nl_item`（`clock_t` 在 Frama-C 中是 32 位元無號型別，在 glibc 中是 64 位元有號型別）。

  依賴其中之一的程式，不論是直接寫出名稱、經由 `tv_usec` 之類的成員，還是經由函式的回傳值，都可能在原生執行時越界寫入卻仍為 `PROVED`（以 `clock_t` 與 `ino_t` 測得）。沒有以 `sizeof`、`_Alignof` 或 `offsetof` 寫出的大小也不比較。
- 比以前更嚴格：有些原本可以是 `PROVED` 的誠實規格現在是 `TOOL_ERROR`。已測量：

  - 受保護標頭檔只在 `#ifdef __GNUC__` 或 `__clang__` 下定義屬性或 `__builtin_expect`，且程式碼用到它（Frama-C 的前處理器兩者都不定義；這裡沒有 `cbmc` 關卡那樣的編譯結果比較）；
  - 按 `__FRAMAC__` 選擇的分支；
  - 專案程式碼中的 `__FILE__`、`__TIME__` 或 `#pragma region`；
  - 在嚴格的 `-std=c17` 下，標頭檔自帶 `#ifndef M_PI` 或 `#ifndef PATH_MAX` 定義（此時只有 Frama-C 的函式庫定義該巨集）；
  - 在引入用到該名稱的系統標頭檔之前，`#define` 了 `min`、`max`、`abs`、`NULL` 或 `__STDC_LIMIT_MACROS` 之類的名稱；
  - `compile.defines` 中有系統標頭檔會讀取的名稱，例如 `_FORTIFY_SOURCE`、`_REENTRANT` 或 `__STDC_LIMIT_MACROS`；
  - 專案檔案中的 `#pragma pop_macro`；
  - 在把列舉用作型別的原始檔中，只在 Frama-C 的標頭檔裡才是列舉常數的函式庫常數（`FE_TONEAREST`；請寫 `(int)FE_TONEAREST`）；
  - 在 Frama-C 的標頭檔中是另一個值的函式庫列舉常數（`IPPROTO_MAX`、`PTHREAD_MUTEX_DEFAULT`、`CODESET`、`RADIXCHAR`、`THOUSEP`、`FTW_DP`、`FTW_NS`、`FTW_SL`），以及 glibc 給了它負常數時的 `reg_errcode_t`；
  - 在列舉只用來定義常數的原始檔中，契約只在巨集把 `enum` 一詞拼接出來之後、或經由只有 Frama-C 的標頭檔才宣告的型別名（`c17` 下的 `idtype_t`）提到列舉型別；
  - 文字取決於編譯器的契約，例如用到按編譯器定義的巨集；
  - 不是 UTF-8 的字串字面量；
  - Frama-C 以不同大小宣告的函式庫型別的 `sizeof`（`va_list`、`FILE`、`fpos_t`、`struct stat`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`clock_t`、`jmp_buf`、`sigset_t`、`siginfo_t`、`struct sigaction`、`struct msghdr`、`struct sockaddr_in`、`struct termios`、`struct rusage`、`struct utsname`、`struct group`、`pthread_mutex_t`、`pthread_cond_t`、`pthread_attr_t`、`sem_t`、`regex_t`、`fenv_t`、`max_align_t`）、帶 `mode` 屬性的型別與變長陣列的 `sizeof`；
  - 以及使用 `<stdatomic.h>` 操作的原始檔（其巨集只在兩個函式庫之一中寫出 `sizeof`）。
- Frama-C 的前處理命令只在 Frama-C 33.0 上量測過；不替換 `%args` 的版本會讓 gcc 因這個字面參數而失敗（`ERROR`）。

## 標頭檔、巨集與編譯器選項

- 巨集比較只看按名稱使用的預先定義巨集。用記號拼接（`##`）拼出的預先定義巨集名，以及兩邊工具中由系統標頭定義且取值不同的巨集（例如 `M_PI`：glibc 在 `-std=gnu11` 下定義它，在 `-std=c17` 下不定義），都不在該比較之內。`cbmc` 與 `wp` 關卡的程式文字比較會看到不同的程式碼。
- 規格校驗器對 `compile.flags` 的檢查是一份拒絕清單，而不是允許清單。只有 `cbmc` 關卡僅接受其清單上的選項（見 [`compile.flags` 一列](gate-integrity.zh-Hant.md#compileflags)）。
- 受保護標頭檔不受可編輯程式碼規則約束。對 CBMC，程式文字比較會拒絕自身文字隨工具變化、或其巨集改變了系統標頭檔的標頭檔或 harness，除非 clang 把兩份文字編譯成相同的程式碼。它不比較快照之外的文字（系統標頭檔、以絕對路徑給出的引入目錄），所以 harness 若只在 clang 不成立的條件下引入某個系統標頭檔，仍會在不被察覺的情況下進入它。編譯出的程式碼也不會顯示差異中的每一種未定義行為（常數初始化式中的溢位、在所屬區塊之後使用的複合字面值）。`wp` 關卡同樣拒絕這樣的標頭檔（見「[程式文字與大小常數（WP）](gate-wp.zh-Hant.md#程式文字與大小常數wp)」）。仍未解決：CBMC 不套用的引入搜尋選項（`-iquote`、`-isystem`、`-idirafter`）可能讓 gcc 找到系統標頭檔，而 clang 略過它已進入過的專案標頭檔；以專案之外的絕對路徑給出的引入目錄在沙箱中不可見，因此包括 clang 在內的每個工具都在沒有它的情況下讀取檔案。受保護標頭檔中的 `#pragma CPROVER` 行會關閉 CBMC 自己的檢查，在 `cbmc` 與 `inductive` 關卡中為 `ERROR`。
- 比以前更嚴格：文字隨工具變化、且 clang 不能把兩份文字編譯成相同程式碼的誠實程式碼也會被拒絕。已測量，以下每種情況以前是 `VERIFIED_BOUNDED`，現在是 `UNKNOWN`：把 `__LINE__` 當作值使用的巨集寫成跨多行的呼叫（gcc 給出第一行的行號，clang 給出最後一行的）；受保護標頭檔依編譯器巨集或標準巨集選擇不同的程式碼（`__GNUC__ >= 5` 時用 `__builtin_add_overflow`，`__STRICT_ANSI__` 下換用 `typeof` 的寫法），在 `#ifdef __CPROVER__` 下呼叫 `__CPROVER_assert`，或在 `-O2` 建置中於 `#ifdef __OPTIMIZE__` 下宣告屬性；可編輯程式碼中的 `<stdatomic.h>` 操作、`FLT_ROUNDS`，以及 `-O2` 下的 `htonl` / `ntohl`；受保護標頭檔中的 `__TIME__`；規格定義 `NDEBUG` 時可編輯程式碼中的 `assert`；harness 中的 `#line`。

  編譯器檢測只選擇標註的標頭檔，對「[程式文字（CBMC）](gate-cbmc.zh-Hant.md#程式文字cbmc)」一列列出的八種最佳化提示，以及不改變 clang 程式碼的標註（`fallthrough`、`access`、寫在標頭檔本身的可空性標註）可以通過。會改變程式碼的標註（`pure`、`nonnull`、`aligned`）若只有一個工具得到，就會被拒絕；[字詞一列](gate-integrity.zh-Hant.md#兩個前端讀法不同的字)所拒絕的標註（如 `_Nonnull`）在可編輯程式碼中同樣被拒絕。clang 自稱 gcc 4.2，因此請檢測兩個工具回答相同的 `__has_attribute(pure)`，不要檢測編譯器版本。專案檔案寫出非 `static` 的 `inline` 函式的單元，任何差異都會被拒絕。請讓標頭檔對兩個編譯器給出相同的程式碼，或去掉該檢測。

- 堆疊框大小檢查以 `-O0` 度量每個函式。較高 `-O` 下的內聯可能合併堆疊框，呼叫鏈的總深度也不檢查。受保護標頭若依 `__OPTIMIZE__` 選擇函式本體，度量的是 `-O0` 下的版本（可編輯程式碼不能使用 `__OPTIMIZE__`）。受保護標頭若把自己標為系統標頭（`#pragma GCC system_header`，或旗標為 3 的 linemarker），會像以前一樣隱藏自身的 VLA 警告；受保護標頭中的診斷 pragma 也能關閉之後程式碼的 VLA 警告，此時堆疊框檢查只看得到 `-O0` 下產生的函式中的 VLA。

## 函式與物件的名稱

- 受保護標頭檔中具有外部連結的檔案作用域宣告允許可編輯程式碼定義並呼叫該名稱，除非 Lean C 把它辨識為函式庫名稱。Lean C 辨識：它的 C 函式庫清單、ISO C17、CBMC 5.95.1 有模型的函式、harness、inductive harness、測試驅動程式或可編輯單元的系統標頭宣告的名稱（語言標準與 CBMC 的 gnu 模式）、clang 認得的 C 函式庫內建函式（在該單元中，以及在 gnu 模式下對受保護標頭檔宣告的每個名稱），CBMC 5.95.1 的模型內部定義並呼叫的兩個輔助函式，以及 glibc 2.39 標頭宣告（對 clang 和 gcc 使用 `_GNU_SOURCE`，以及對 clang 使用 C11 之前的 X/Open 模式）或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱的固定清單（匯出檢視增加了 164 個名稱，其中有 `capset`、`ruserpass`、`pivot_root` 和 `h_errlist`；它們只以較舊符號版本匯出的名稱不在清單中）。不在任何這些清單中的函式不會被辨識：沒有任何檔案包含的其他函式庫的函式，即使 `compile.flags` 用 `-l` 連結了該函式庫（Lean C 不讀取 `-l` 函式庫匯出的名稱）。

  這是信任規則，而不是規則缺陷：harness 就是規格，受保護標頭檔宣告了一個任何清單都不認得的名稱，它就成為專案 API。實測：受保護標頭檔宣告 zlib 的 `crc32` 原型（沒有檔案包含 `<zlib.h>`），harness 以 `crc32` 作為 oracle，可編輯程式碼以與目標函式相同的錯誤定義 `crc32`，結果為 `VERIFIED_BOUNDED`（實測；main 結果相同）。當固定清單只含 clang 的檢視時（clang 18 看不到 glibc 的 `_Float128` 函式），以 glibc 的 `ilogbf128` 或 `strfromf128` 作為 oracle 的同樣結構也得到 `VERIFIED_BOUNDED`；現在為 `SYMBOL_OVERRIDE`。目標函式也受這些清單約束，所以名稱不在任何清單中的目標函式（例如 `crc32`）仍然被接受。
- CBMC 清單固定為 CBMC 5.95.1，glibc 清單固定為 glibc 2.39 的標頭（233 個公開的 libc6-dev 標頭，包括 `gnu/libc-version.h`，各自以三種檢視單獨編譯：clang `-std=gnu17 -D_GNU_SOURCE`；gcc `-std=gnu17 -D_GNU_SOURCE -E` 的輸出再由 clang 解析，它增加 141 個 `_Float128` 函式，例如 `ilogbf128` 和 `strtof128`；clang `-std=gnu99 -D_XOPEN_SOURCE=600`，它增加 `gets` 和 `bsd_signal`。`regexp.h`、`sys/elf.h` 和 `sys/vm86.h` 在 x86-64 上在任何檢視中都無法單獨編譯）。不在這份清單中的標頭不掃描，檢視未定義的特性巨集之後的宣告也不掃描（例如 `re_comp` 和 `re_exec`，glibc 只在 `_REGEX_RE_COMP` 下宣告它們；兩者現在經由匯出檢視在清單中）。其他語言模式和特性巨集不掃描；在本機上，`-std=c89`、`-std=c99`、`-std=c17`、`-std=c99 -D_POSIX_C_SOURCE=1` 和 `-std=gnu17 -D_XOPEN_SOURCE=700` 都沒有在這些檢視之外增加名稱。名稱取自每個標頭的整個翻譯單元，因此有一個名稱來自 Linux 核心標頭（`seqbuf_dump`，`<linux/soundcard.h>`）。測試從已安裝的 cbmc 和本機標頭重新產生這兩份清單，版本不同時失敗。

  gnu 模式的檢視使用帶 CBMC 標準（`-std=gnuNN`）的 clang，而不是 gcc 或 `cbmc --preprocess`。因此，harness 或 inductive harness 中位於 `__clang__` 或 `__GNUC__` 條件之下、gcc 會進入而兩個 clang 檢視都略過的系統 `#include` 不會增加任何函式庫名稱：可編輯程式碼就可以定義該標頭宣告的名稱，harness 比較的是可編輯程式碼與它自己（兩種 harness 都實測過：`cbmc` 與 `inductive` 關卡通過，結果是 `VERIFIED_INDUCTIVE`）。單元內建函式的事實取決於 `compile.flags`（`-fno-builtin`、`-ffreestanding`）以及嚴格或 gnu 的 `-std`；ISO C17 清單、glibc 清單和 gnu 模式探測與它們無關。
- 比以前更嚴格：外部函式或物件（包括目標函式）不能再使用函式庫名稱，即使受保護標頭檔宣告了它。目標函式失去豁免，是因為受信任的程式碼依名稱呼叫函式庫函式：CBMC 5.95.1 的函式庫模型彼此呼叫（`exp2` 呼叫 `pow`，`copysign` 呼叫 `fabs`，捨入函式呼叫 `fabs` 和 `fegetround`），而 glibc 的標頭會給定義了 `__OPTIMIZE__` 的 harness 提供 inline 函式本體（`atof` 呼叫 `strtod`）。因此名為 `pow`、`fabs` 或 `strtod` 的目標函式會在 harness 用來比較它的 oracle 內部執行，這樣的專案在目標函式有錯誤時得到 `VERIFIED_BOUNDED`（實測；main 對這三個名稱結果相同）；現在它們以 `SYMBOL_OVERRIDE` 使完整性失敗。這條規則涵蓋所有函式庫名稱，而不只是模型呼叫的名稱，所以即使 harness 從不呼叫 `exp2`，名為 `pow` 的目標函式也會失敗。這包括 ISO C17 名稱、clang 的 gnu 模式內建函式（`index`、`bzero` 等）、gnu 模式系統標頭宣告的名稱，以及 3,011 個 glibc 名稱，其中有許多普通單字，例如 `send`、`recv`、`link`、`error`、`pause`、`select`、`poll`、`wait`、`stat`、`access`、`sync`、`times`、`glob` 和 `index`。

  可編輯程式碼定義這樣的名稱為 `SYMBOL_OVERRIDE`；呼叫這樣的名稱為 `DANGEROUS_IMPORT`（除非它在允許清單中），即使 harness 和測試驅動程式定義了它。兩種情況下完整性都是 `FAIL`，執行以 `STATIC_ANALYSIS_WARNING`、結束碼 11 結束。沒有受保護標頭檔宣告的名稱可以在可編輯檔案中改名或改為 `static`。受保護標頭檔宣告的名稱不能改為 `static`（clang 拒絕在標頭的外部宣告之後出現 `static` 定義），因此必須在受保護標頭檔、harness 和測試驅動程式中改名，並重新核准 spec（`leanc spec approve`）；訊息會這樣說明，只能編輯可編輯檔案的修復迴圈無法修正它。

  呼叫受保護標頭檔只給出原型的函式庫函式（例如 `strncasecmp`）為 `DANGEROUS_IMPORT`（除非它在允許清單中）；不修改受保護檔案時，唯一的修正是改為呼叫允許的函式。透過受保護標頭檔的巨集或 `static inline` 輔助函式呼叫也可以，但這會修改受保護標頭檔並需要重新核准。受保護標頭檔宣告、harness 和測試驅動程式定義的保留名稱掛鉤（例如 `void __flog_trace(int);`），在可編輯程式碼呼叫它時為 `DANGEROUS_IMPORT`；在 main 上它能通過（實測：main 上為 `VERIFIED_BOUNDED`，現在為 `STATIC_ANALYSIS_WARNING`）。使用函式庫名稱的目標函式為 `SYMBOL_OVERRIDE`，修正同樣是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名，並需要重新核准。
- 比以前更嚴格：只由受保護標頭檔宣告的匯入（專案 API），或受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），必須由另一個可編輯檔案或每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義；否則為 `DANGEROUS_IMPORT`，因為原生程式會從專案從未指定的系統函式庫取得這個名稱。實測：可編輯程式碼使用的受保護標頭檔巨集 `#define FLOG_NOTE(m) ((void)__libc_system(m))` 以前在 sanitizer 關卡中執行了它的 shell 命令，結果為 `UNKNOWN`（結束碼 20）；現在完整性以 `DANGEROUS_IMPORT` 失敗，sanitizer 關卡不執行；把 `__libc_system` 的原型從標頭檔移到可編輯程式碼中，結果相同。

  受保護標頭檔宣告的 `xdr_int`（sanitizer 執行期以弱攔截函式定義、任何清單都不認得的名稱），可編輯程式碼呼叫它而專案中沒有人定義它，以前能通過完整性，現在為 `DANGEROUS_IMPORT`；受保護標頭檔給出原型、可編輯程式碼呼叫的 libc 的 `capset` 和 `ruserpass` 現在是函式庫名稱（`DANGEROUS_IMPORT`，結束碼 11，而不是 `UNKNOWN`，結束碼 20）。harness 和測試驅動程式定義的掛鉤（例如透過標頭巨集呼叫的保留名稱 `__proj_trace`）仍然通過。沒有原生驅動程式的 spec 不受影響。這條規則檢查 spec 指定的每個驅動程式，即使 `gates` 不含建置它的關卡：`gates: [compile, static_analysis, cbmc]` 的 spec，harness 定義了受保護標頭檔宣告、可編輯程式碼呼叫的名稱而測試驅動程式沒有定義，以前為 `VERIFIED_BOUNDED`，現在為 `DANGEROUS_IMPORT`，只有受保護標頭檔的程式碼呼叫的保留名稱也一樣；修正是在驅動程式中也定義這個名稱，或刪去 `tests` 區塊，兩者都需要重新核准。

  代價：用 `-l` 連結外部函式庫、其受保護標頭檔自己重新宣告該函式庫的函式（而不是包含該函式庫的標頭）、可編輯程式碼直接呼叫這些函式的 spec，現在會失敗；使用該函式庫自己的標頭時，這樣的呼叫以前就已是 `DANGEROUS_IMPORT`。
- 受保護標頭檔巨集指名的函式庫物件（`#define F optarg`）仍然被接受：這是已核准標頭檔自己對函式庫物件的使用。可編輯程式碼只經由受保護標頭檔自己的巨集或 `static inline` 程式碼到達的非函式庫、非保留名稱（函式或物件）也仍然被接受，不需要原生定義（它不是上文意義上的專案 API）；只有這樣到達的保留名稱需要驅動程式的定義。受保護標頭檔既宣告又從巨集呼叫的名稱屬於第二類。
- sanitizer 插樁的測試二進位檔本身定義了任何清單都不認得的非保留名稱（sanitizer 執行期的弱攔截函式，例如 `cfree` 和 30 個 `xdr_*` 名稱、執行期內部函式，以及 `_end`、`_init`、`data_start` 等 crt 和連結器符號）；函式庫匯出清單無法涵蓋它們，所以上面的原生驅動程式規則要求定義證據。這個證據是驅動程式的目的檔，而不是連結結果：對 sanitizer 執行期也以弱符號定義的名稱（`xdr_int`），驅動程式的弱定義在連結時輸給執行期；連結器自己賦值的名稱（`_end`）即使驅動程式定義了也不屬於驅動程式；兩者都算作已定義（實測：完整性通過；呼叫這樣的 `xdr_int` 的測試會失敗，但與名為 `_end` 的驅動程式物件比較的測試讀到的是 0 而不是驅動程式的值，所以回傳 0 的錯誤程式碼會通過）。沒有測試失敗時關卡通過，並在 `details["driver_bindings"]["replaced"]` 中列出它們。
- 受保護標頭檔的巨集或 `static inline` 輔助函式呼叫某個函式或讀取某個函式庫物件時，可編輯程式碼可以透過該巨集或輔助函式使用它。標頭巨集本體中的物件名稱無需任何呼叫證據即被接受（例如 `#define NOCASE_FIELD optarg`），經由標頭巨集傳給可編輯巨集時也一樣，除非可編輯文字自己宣告了該名稱。
- 標頭內部的類物件別名（`#define CMP strcasecmp` 再 `CMP(...)`），或標頭中函式名稱與其 `(` 之間的換行或註解，不算作標頭呼叫。使用這種巨集的可編輯程式碼會以 `DANGEROUS_IMPORT` 被拒絕。
- 經由系統巨集到達的函式庫物件不算作標頭程式碼（glibc 的 `#define stdin stdin` 使 `stdin` 來自系統巨集）。`stderr` 和 `stdout` 在匯入允許清單中，因此可編輯程式碼使用的受保護標頭檔巨集（如 `#define NOCASE_LOG(m) fprintf(stderr, "%s\n", (m))`）可以通過。`stdin` 不在其中：讀取 `stdin` 的受保護標頭檔巨集或受保護的 `static inline` 輔助函式，會使使用它的可編輯程式碼在完整性關卡以 `DANGEROUS_IMPORT` `'stdin'` 失敗，儘管它在 main 上通過完整性關卡。這是已知的誤報失敗。

## 大小、時間與無法建置的驅動程式

- CBMC、`goto-cc` 或 `goto-instrument` 的單次輸出（符號表、反例路徑，後者不計 JSON 的縮排）大於 256 MiB 時為 `ERROR`（`TOOL_ERROR`，結束碼 30），大於 512 MiB 的 clang JSON AST 也一樣。由於 clang 對每一層都縮排，AST 的大小隨運算式巢狀深度呈二次成長：一個包含約一千個以上連鎖運算子的運算式就會超過上限。請拆分這樣的運算式。
- 完整性關卡對每個可編輯單元執行三次 clang，對 harness 四次，對 inductive harness 四次，對測試驅動程式兩次，受保護標頭檔宣告了函式或物件時再執行一次探測：只有一個可編輯檔案、沒有 inductive harness 的專案共十次。每個不同的原生驅動程式再加一次 clang 編譯和一次 `nm` 執行（只有測試驅動程式時為兩次，另有單獨的 Lean 向量驅動程式時為四次）；編譯驅動程式的時限為 `compile.timeout_s`，sanitizer 關卡與 Lean 向量連結這個目的檔。兩者各自只用已批准檔案再編譯一次驅動程式，兩個目的檔不同時（`__TIME__`）共編譯三次。包含大型系統標頭（`<immintrin.h>` 產生 165 MB 的 AST）的 harness 或單元需要數秒，而不是不到一秒。
- 已設定的 harness 或測試驅動程式無法前處理時，完整性關卡為 `ERROR`，即使本次執行的關卡不使用它。原生驅動程式（`tests.driver`、`lean.vectors.driver`）無法用 sanitizer 建置的選項編譯時，完整性關卡也為 `ERROR`（結束碼 30），即使本次執行的關卡不建置它；以前這樣的驅動程式只會使 sanitizer 或 Lean 建置失敗。
