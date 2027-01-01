# `sanitizer` 關卡

[README](../README.zh-Hant.md) · [English](gate-sanitizer.md) · [简体中文](gate-sanitizer.zh-Hans.md) · **繁體中文**

`sanitizer` 關卡把已批准的測試驅動程式與可編輯程式碼一起編譯，並在沙箱中以 AddressSanitizer、UndefinedBehaviorSanitizer 與 LeakSanitizer 執行每個測試案例。它只回報測試所走路徑上的錯誤。本頁說明測試程式如何建置、洩漏檢查看不到什麼，以及記憶體洩漏時附帶的額外證據。

目錄：

- [測試程式如何建置](#測試程式如何建置)
  - [sanitizer 建置](#sanitizer-建置)
- [洩漏檢查看不到什麼](#洩漏檢查看不到什麼)
  - [記憶體檢查的侷限](#記憶體檢查的侷限)
- [洩漏的區塊在哪裡遺失：`ownership_trace`](#洩漏的區塊在哪裡遺失ownership_trace)

## 測試程式如何建置

### sanitizer 建置

測試、所有權追蹤和 Lean 向量的建置都在 `compile.flags` 之後加上 `-fno-builtin -fno-optimize-sibling-calls`，這樣 clang `-O1` 無法刪除未使用的配置（`malloc`、`strdup`、`aligned_alloc`、C++ `new`），也無法刪除包裝函式的堆疊框。`compile.defines` 或 `compile.flags` 含 `NDEBUG` 時，測試驅動程式與 Lean 向量驅動程式在這些選項之後以 `-UNDEBUG` 編譯，否則它們的 `assert()` 什麼也不檢查；可編輯原始檔仍保留 `NDEBUG`。如果受保護標頭檔因此對驅動程式與對受測檔案有不同的程式碼，或驅動程式用到的巨集有不同的定義，該關卡為 `INCONCLUSIVE`。

專案檔案自己定義 `NDEBUG`，因而改變驅動程式的某一行、或它會執行到的受保護標頭檔函式的某一行時（那裡的 `assert()` 什麼也不檢查）也一樣：請移除該 `#define`，或在它之後、`#include <assert.h>` 之前寫 `#undef NDEBUG`。檢測程式碼與 `-fno-builtin` 也會改變最佳化器所做的事：clang 18.1.3 從 `-O1` 起把 `*low = word; return word > 1 ? size : 1;` 編譯錯，在這些建置中卻不會。因此所有測試案例都通過之後，sanitizer 關卡用 compile 關卡的目的檔（`language.standard`、`compile.flags` 與 `compile.defines` 原樣，沒有 sanitizer）和以同樣選項編譯的驅動程式把它們全部再執行一次；Lean 測試向量也在那裡再執行一次。

只在那裡失敗的案例是測試失敗（「in the project's own build」，規則 `own-build-...`）：沒有任何 sanitizer 回報的未定義或未指定行為，或編譯器的錯誤；請換一種寫法（`word < 2 ? 1 : size`）或改變最佳化等級。沒有最佳化等級時，這個程式可能比有 sanitizer 的程式（`-O1`）慢，因此每個案例有六倍的 `timeout_s`。它以 SIGILL 結束時，可能是這台處理器沒有 `-march=skylake-avx512` 之類選項所允許的指令。`tests.memory_mb` 限制它的整個位址空間；需要 sanitizer 執行期函式的驅動程式會與該執行期連結

## 洩漏檢查看不到什麼

### 記憶體檢查的侷限

`limitations` 列出洩漏檢查看不到的部分；只有關卡得出判定（`PASS` 或 `FAIL`）的檢查才算數。LeakSanitizer 只回報不可達的區塊。沒有 CBMC `memory-leak` 判定時，只在測試路徑上檢查洩漏。CBMC 不檢查對齊、嚴格別名、`restrict`、由空指標算出而沒有存取的位址（`&p->m`），也不檢查 Lean C 不知道指標來自哪個陣列時、在同一配置內子物件之間的溢位（程式把指標存放在記憶體中、轉型為結構指標，或經由函式指標傳遞；`p->a[i]`、`q = p->a; q[i]` 與函式庫呼叫會被檢查，經由參數或函式傳回值也一樣）

## 洩漏的區塊在哪裡遺失：`ownership_trace`

C 專案出現 LeakSanitizer 失敗時，`ownership_trace` 保存對該洩漏測試案例做插樁重放得到的證據。它不參與判定。C++ 測試程式不追蹤。如果某個測試案例的程式從第二個執行緒、從一個以上的行程（fork）、或從繼承了追蹤環境的被追蹤程式映像的第二次啟動中呼叫被追蹤程式碼或被追蹤的配置函式，或者在追蹤執行期忙碌時於訊號處理函式中執行被追蹤程式碼，`details["ownership_trace"]` 中只會有一條說明而沒有證據。fork 出的子行程只有在它是唯一呼叫過被追蹤程式碼或 `malloc`/`calloc`/`realloc`/`free` 的行程時才保留證據：父行程在 fork 之前或之後做過這類呼叫就會失去證據。偵測不到的情況：從不呼叫被追蹤程式碼或被追蹤配置函式的執行緒或子行程、去掉追蹤環境後程式映像的第二次啟動，以及在執行期閒置時執行的訊號處理函式。內容如下：

- `allocation`：配置點。
- `released_at`：同一配置點的記憶體在其他路徑上被釋放的位置。
- `loss` 與 `function`：最後一個參考消失時間的上界。只有在某次檢查中被列為 Direct 洩漏才算證據；LeakSanitizer 的掃描是保守的，掃描中仍找到看似指標的值並不能證明任何事。`loss` 是以下之一：
  - `lost-during-call`：該記憶體在呼叫 `function` 期間配置，且在 `function` 返回前已不可達，所以是在 `function` 或其被呼叫者中遺失的。這是唯一的強結論。
  - `unreachable-by-return`：`function` 不在配置時的呼叫堆疊上，到它即將返回時已沒有任何參考。這不說明是在哪裡遺失的。
  - `unreachable-by-next-event`：在 `function` 返回後的第一個被追蹤事件之前，於 `function` 或其呼叫者中遺失。如果之後沒有被追蹤事件，則是在程式結束前遺失；只有當該記憶體是在這次 `function` 呼叫期間配置時才會這樣判斷。
  - `not-localised`：程式結束前沒有任何檢查發現它不可達。仍會回報 `released_at`。
- `returned_to`：`function` 返回到的呼叫點；被 inline 的函式，或從程式映像之外被呼叫的函式（例如由 libc 呼叫的 `qsort` 比較函式）不提供。經由 inline 輔助函式的遞迴也可能使它缺漏。

`details["ownership_trace"]["cases"]` 說明某個失敗為什麼沒有證據。由 `malloc`、`calloc`、`realloc` 以外的配置函式（例如 `strdup`、`aligned_alloc`、`posix_memalign`、`getline`、`asprintf`）配置的洩漏記憶體不被追蹤；這種洩漏會得到說明 "direct leak(s) whose allocation the trace did not record"。在由函式庫程式碼呼叫的回呼（例如 `qsort` 比較函式）中發生的洩漏，只會比對到配置呼叫堆疊從該回呼出發、可經過可編輯的呼叫者、再進入專案之外堆疊框的失敗。同一行上兩個這樣的洩漏如果證據不同，會得到 "conflicting evidence; none attached"。

配置呼叫堆疊在 20 框處被截斷的失敗，只有在該測試案例的每個 direct 洩漏都被追蹤並搜尋過時，才能依可見的堆疊框比對；這時說明為 "attached (its allocation stack is cut at 20 frames; matched by the visible frames only)"。同一行上來自多層遞迴的洩漏會被當成同一個被追蹤的配置，因此證據描述的可能是另一層呼叫，而不是該失敗自己的那塊記憶體。loss 標籤來自 LeakSanitizer 的可達性檢查，它對堆疊的掃描是保守的，所以堆疊上殘留的舊值可能使標籤晚於真正的遺失點。

修復 prompt 會以明確標籤顯示同樣的證據。它不會指出執行的是哪一行 `return`。受測程式碼執行在被追蹤的行程中，因此它能偽造或隱藏這些證據（例如透過繼承的檔案描述符向追蹤日誌附加行，關閉該描述符後重新開啟同一個編號，或在 stderr 輸出探針標記、追蹤執行期的失敗標記或形似 LeakSanitizer 的行）：證據可能因此錯誤或缺漏，但判定不受影響。
