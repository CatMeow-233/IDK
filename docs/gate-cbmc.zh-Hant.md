# `cbmc` 關卡：執行、harness 與重放

[README](../README.zh-Hant.md) · [English](gate-cbmc.md) · [简体中文](gate-cbmc.zh-Hans.md) · **繁體中文**

`cbmc` 關卡讓模型檢查器 CBMC 在迴圈界限內探索已批准 harness 的每一次執行。本頁說明有哪些 CBMC 執行、需要多久，harness 應該怎樣寫，Lean C 如何確保 CBMC 與編譯器讀到相同的文字，以及如何在編譯後的程式上再試一次結果。CBMC 與編譯器計算不同之處見[另一頁](gate-cbmc-c-code.zh-Hant.md)。

這些規則堵住了「關卡通過、但程式碼其實沒被真正檢查」的漏洞；仍未堵住的列在[限制](limitations.zh-Hant.md)中。它們都不會把失敗變成成功。

每一節原本是同一張表格中的一列，所以文中把各節稱為「列」；連結指出所指的是哪一節。

目錄：

- [執行、界限與時間](#執行界限與時間)
  - [自我迴圈（CBMC）](#自我迴圈cbmc)
  - [迴圈界限（CBMC）](#迴圈界限cbmc)
  - [時限（`cbmc`、`inductive`）](#時限cbmcinductive)
  - [第二個 SAT 求解器（`cbmc`、`inductive`）](#第二個-sat-求解器cbmcinductive)
  - [任意大小的堆積區塊（`cbmc`）](#任意大小的堆積區塊cbmc)
  - [長度不同的表（`cbmc`）](#長度不同的表cbmc)
  - [契約安全檢查](#契約安全檢查)
  - [CBMC 內部錯誤](#cbmc-內部錯誤)
- [harness 怎樣寫](#harness-怎樣寫)
  - [vacuity 建置（CBMC）](#vacuity-建置cbmc)
  - [未到達的程式碼（CBMC）](#未到達的程式碼cbmc)
  - [harness 如何回報失敗（CBMC）](#harness-如何回報失敗cbmc)
  - [結尾沒有 `return` 的函式（CBMC）](#結尾沒有-return-的函式cbmc)
  - [無函式本體的函式（CBMC）](#無函式本體的函式cbmc)
  - [未宣告的函式（CBMC）](#未宣告的函式cbmc)
  - [隱式 int 宣告、移位位數（CBMC）](#隱式-int-宣告移位位數cbmc)
  - [會指定的 harness 條件](#會指定的-harness-條件)
- [Lean C 補上的檢查](#lean-c-補上的檢查)
  - [CBMC 漏掉的檢查](#cbmc-漏掉的檢查)
- [CBMC 與編譯器讀到相同的文字](#cbmc-與編譯器讀到相同的文字)
  - [進入的檔案（CBMC）](#進入的檔案cbmc)
  - [程式文字（CBMC）](#程式文字cbmc)
  - [共用定義（CBMC，C）](#共用定義cbmcc)
  - [CBMC 前處理選項（CBMC）](#cbmc-前處理選項cbmc)
  - [`#pragma CPROVER`（CBMC）](#pragma-cprovercbmc)
  - [`__CPROVER_` 名稱（CBMC）](#__cprover_-名稱cbmc)
- [在編譯後的程式上再試一次](#在編譯後的程式上再試一次)
  - [原生重放（CBMC）](#原生重放cbmc)
  - [CBMC 也必須有的執行（CBMC）](#cbmc-也必須有的執行cbmc)

## 執行、界限與時間

### 自我迴圈（CBMC）

verify 與 vacuity 執行在 `--unwinding-assertions` 之後傳入 `--no-self-loops-to-assumptions`。沒有它時，CBMC 會把跳回自己的迴圈（`for (;;) {}`、`while (1);`、`L: goto L;`、`while (k > K) {}`）變成假設並丟棄到達它的路徑，於是在允許的輸入上原生會卡住的程式碼也會得到 `VERIFIED_BOUNDED`；有了它，這種迴圈會使展開斷言失敗（`INCONCLUSIVE`，狀態 `UNKNOWN`）

### 迴圈界限（CBMC）

`verification.unwind` 是 CBMC 展開任何迴圈或遞迴的上限。許多迴圈幾輪就結束，展開到上限只會花費時間與記憶體。verify 執行用掉 2.5 秒 CPU 時間、而且 CBMC 在界限處截斷了某個迴圈時，Lean C 在它旁邊尋找更小的界限：CBMC 不帶性質檢查執行，每個迴圈從一輪開始，只有展開斷言失敗的迴圈才放大界限，而且不超過已批准的界限（`unwind`，或該迴圈在 `unwindset` 中的條目）。之後該關卡的執行使用這些界限；若它們降低的迴圈不到被截斷迴圈的一半、節省的輪數又不到五分之一，這次執行就繼續，只有觸及上限之後的執行或改寫過的程式文本才使用它們。只有 CBMC 在同一次執行中證明沒有迴圈需要更多輪時，成功才算數；否則以已批准的界限重新執行。這樣找到的違反是真實的違反。若某個輸入需要的輪數超過已批准的界限，這次執行不可能以成功結束；這時以其他迴圈的較小界限重新執行，可以更早找到錯誤。

判定的範圍說明與 `details["loop_bounds"]` 列出這些界限。尋找最多用 2 秒加上旁邊那次執行時間的五分之一；某次執行觸及上限之後，再最多用 `timeout_s` 的十分之一。仍然觸及上限的執行會指出被截斷的迴圈與不夠大的界限；還有更小的數字沒試過時，也給出一個 `verification.unwindset` 條目作為例子（診斷 `loop-bounds`）。正確的數字要由你判斷：`sort()` 的迴圈 0 最多跑 8 次時寫 `{"sort.0": 9}`，`walk()` 最多自我呼叫 3 層時寫 `{"walk": 3}`。兩個檔案各有一個 static 函式 `sort()` 時，CBMC 把第二個叫作 `sort$link1`，它的條目要用這個名稱。觸及上限的 vacuity 執行會以 `--slice-formula` 重新執行：它丟棄探針用不到的部分、保留每個假設；它的路徑缺少輸入，所以原生重放不使用它們

### 時限（`cbmc`、`inductive`）

`verification.timeout_s`（乘以 `--timeout-scale`）以 CPU 秒計，作用於這兩個關卡的每一次工具執行，所以在忙碌的機器上等待其他程式不會耗掉它。牆鐘仍會在四倍秒數後終止執行；關卡執行滿 `timeout_s` 的八倍後不再有這段額外時間，之後的每次執行只有 `timeout_s` 秒牆鐘時間。若某次執行觸及時限時還有其他執行同時進行（`--jobs`），會先停下它們，讓它以完整時限單獨重跑一次，之後才回報 `TIMEOUT`。`TIMEOUT` 的訊息會寫明觸及的是哪個時限，若時間花在 SAT 求解器上，也寫明先縮小什麼；另有一條診斷寫明 CBMC 停在哪個階段（[docs/spec-format.md](spec-format.md)）。其他關卡的 `timeout_s` 是牆鐘時間。

### 第二個 SAT 求解器（`cbmc`、`inductive`）

CBMC 自己的 SAT 求解器（MiniSat）所需的時間取決於子句的順序：同一個正確的程式可能只要十分之一秒，也可能要幾分鐘。某一次求解呼叫用掉的 CPU 時間超過 10 秒加上該次執行在這次呼叫之前所用時間的 10 倍時，若裝有 CaDiCaL（`LEANC_CADICAL`），它就與這次執行輪流進行：先暫停這次執行，讓 CBMC 用 CaDiCaL 執行到用掉被暫停者兩倍的 CPU 時間，再讓被暫停的執行繼續到用掉 CaDiCaL 兩倍的時間，如此交替，直到其中一個給出回答。兩者各有完整的時限，記憶體合計不超過 `memory_mb`。沒有沙箱，或這次執行已佔用超過 `memory_mb` 的五分之一時，不會暫停：它繼續到 10 秒加上呼叫之前所用時間的 40 倍，然後被停下，改用 CaDiCaL 在剩下的時限內重跑。

`timeout_s` 不超過 10 時從不切換。只有 CBMC 正常結束、求解器的每個回答都帶有相應的結束碼（CBMC 自己不檢查），並且回答沒有否認另一次執行已經找到的解時，回答才算數。沒有得到這樣的回答時，由使用 CBMC 自己求解器的執行決定，與沒有 CaDiCaL 時相同（被停下的會以完整時限重新開始）；所以一次 `TIMEOUT` 最多要花兩倍的時間，需要單獨重跑時（見[上一列](#時限cbmcinductive)）再加倍。`details.solver` 寫明每次執行由哪個求解器回答，假設中列出由 CaDiCaL 回答的執行。兩個求解器判定的是同一個公式，但反例可能顯示不同的值。CaDiCaL 會把找到的每個解代回公式核對；兩個求解器的「無解」都沒有東西來核對

### 任意大小的堆積區塊（`cbmc`）

執行時才知道大小的區塊（`malloc(n * sizeof *p)`、`malloc(strlen(s) + 1)`、倍增的 `realloc`）使 CBMC 的記憶體用量隨存取次數的平方增長：把五個值放進會成長的陣列用了 3.4 GB，把一行文字拆成複製的單字超過 4 GB。這類程式的第一次執行，或之後取代它給出結論的執行（精確的寫入、指標檢查），用掉 5 秒 CPU 時間或用盡記憶體時，Lean C 讓 CBMC 找出實際出現的大小，再以每種大小各一個區塊驗證該程式（分別為 0.4 GB 與 1 GB）。同一次執行中的檢查證明沒有其他大小；檢查不成立、有大小超過 125 位元組，或這次執行超過 40 秒時，再以任意大小的區塊與完整的限制執行。

第一次執行中 CBMC 處理陣列不到 1 秒，或大小很多時，先這樣執行；若時間或記憶體用盡，每種大小各一個區塊的執行也得到完整的限制。以 `sizeof` 測量含指標的型別，且既不呼叫 `realloc` 也不呼叫 `memcpy`、`memset` 一類函式的程式，只有這時才改用每種大小各一個區塊。某次執行找到的較小迴圈界限（「[迴圈界限](#迴圈界限cbmc)」一列）在下一次執行中先試，那次執行必須自己證明它們，如同必須自己證明大小的清單。三種給出結論的執行中，每一種的所有嘗試連同尋找，用 CBMC 自己的求解器最多花四倍 `timeout_s` 加 55 秒的 CPU 時間；CaDiCaL 輪流執行的時間另計，最多同樣多。`details.notes` 列出這些大小。

### 長度不同的表（`cbmc`）

同一個函式填寫兩張表時（`reset(team->slots, few); reset(all, count);`），CBMC 也會走較短那張表結尾之後的各輪。該表位於結構內時，那裡的每次寫入都使公式乘以成員的個數：結構內兩筆記錄、另一張表七筆時，關卡用盡記憶體；五筆時，所用時間是加入「跨成員寫入」檢查（它列出每個被改變的位元組）之前的 6 到 12 倍。現在 Lean C 在每個可能到達那裡的寫入處斷言它從物件之內開始，斷言失敗之後 CBMC 不再繼續（兩個程式都只需幾秒）。只有寫入本來就是錯誤時該斷言才失敗：`a store behind the end of the object that the pointer points into`

### 契約安全檢查

`contract.safety` 中的檢查會加入 CBMC 的性質檢查；規格雜湊不變

### CBMC 內部錯誤

不變式違規報告為 `TOOL_ERROR`（「CBMC internal error」），並附上 File/Condition/Reason 摘錄，而不是記憶體不足提示

## harness 怎樣寫

### vacuity 建置（CBMC）

在任何 CBMC 執行之前，每個可編輯原始檔與 harness 都在沒有 `-DLEANC_VACUITY_CHECK` 的情況下前處理一次（`cbmc --preprocess`，使用 `SOURCE_DATE_EPOCH` 設為執行開始時讀取的一次時鐘值，所以該次執行的所有 CBMC 文字有相同的 `__DATE__` 與 `__TIME__`，且 `__DATE__` 即建置日期；`__TIME__` 仍可能與編譯關卡相差兩者之間的秒數，而在編譯關卡之前跨越午夜的執行會得到兩個日期），之後若有 vacuity 執行，再在有該巨集的情況下前處理一次。文字寫入 `build/cbmc/verify/` 與 `build/cbmc/vacuity/`（`<path>.i`），verify、coverage 與 vacuity 執行只讀取這些檔案（由「[列舉、位元欄位、union（CBMC）](gate-cbmc-c-code.zh-Hant.md#列舉位元欄位unioncbmc)」一列轉換的單元則讀取該列所述的副本），所以不論 harness 從時鐘或檔案系統讀到什麼（例如對執行輸出使用 `__has_include`），每次執行檢查的都是比較過的文字。

`cbmc --preprocess` 即使前處理器失敗也以 0 結束，所以 stderr 上的 `PREPROCESSING ERROR` 行（`#include` 了不存在的檔案、`#error`）、不是有效 UTF-8 的輸出（例如常值中的 Latin-1 位元組 `é`：`.i` 檔保存的位元組會與被編譯的原始檔不同）以及沒有原始檔本身 linemarker 的輸出，同樣是 `ERROR`（`TOOL_ERROR`）。CBMC 自帶的函式庫模型以 CBMC 的預設設定前處理：`compile.flags` 與 `compile.defines` 中的 `-D` 與 `-I` 只作用於專案的程式碼，所以模型看不到對它所檢查之巨集的 `-D`（例如 `MAP_UNINITIALIZED`，`mmap` 模型把它當作 0），也看不到 `-I` 用來取代系統標頭的標頭。

把程式碼位置上的每個 `LEANC_REACH` 展開（同一行上的 `__CPROVER_assert(0, "leanc_reach:" "label")`，字串常值內的文字不算，經由 `.` 或 `->` 呼叫的也不算）替換為 `((void)0)` 之後，一個單元的兩份文字必須完全相同。否則關卡為 `ERROR`（`TOOL_ERROR`），且不啟動任何 CBMC 執行：直接或透過字串化探針依據 `LEANC_VACUITY_CHECK` 分支的 harness，會顯示到達探針的是另一個程式，而不是被驗證的程式。vacuity 文字中的每個這種位置，都需要在它的檔案、行與標籤上有一個屬於它自己的已回報探針（CBMC 丟棄的程式碼裡透過別名寫的探針不會被回報）；沒有的位置就是 vacuous harness（`INCONCLUSIVE`，狀態 `UNKNOWN`）。vacuity 執行只判定探針（以 `cbmc --show-properties` 列出、以 `--property` 選取），不會再證明一次其他斷言；清單無法讀取，或 CBMC 對某個選取的探針沒有給出結果或無法判定時為 `ERROR`

### 未到達的程式碼（CBMC）

該關卡通過時，一次 `cbmc --cover location` 執行會在驗證假設中列出沒有任何執行到達的程式碼：可編輯原始檔與 harness 檔中（至少）從未進入的函式與含有從未到達的程式碼的行。它只在一種情況下改變判定：如果它顯示沒有任何執行進入 `target.function`，就沒有驗證到這個函式的任何內容，該關卡為 `INCONCLUSIVE`（`UNKNOWN`），並列出 harness 會到達的可編輯函式。`main()` 根本無法呼叫目標時也一樣，且不需要這次執行；只由另一個可編輯函式呼叫的目標算是有進入，另一個檔案裡同名的 `static` 函式則不是目標。沒有答案時，假設中會寫明不知道 harness 是否進入目標。位於這種 harness 行上的斷言只是因為沒有執行去計算它才成立，而關卡仍會通過：這不是拒絕的理由，因為正確的函式可能從不走這條路徑（界限排除了所有錯誤時的 `if (rc != OK) assert(out == NULL)`），而證明某一行不可到達，CBMC 所需的時間可能超過整個驗證。

必須到達的分支請放入 `LEANC_REACH`。每一行只看其中最先的程式碼，因此寫在一行上的 `if (rc != OK) assert(out == NULL);` 不會列出。同樣不會列出：阻斷所有路徑的假設之後的程式碼、與函式右大括號同在一行的程式碼、沒有任何地方引用的 static 函式、帶有 `__CPROVER_HIDE` 標籤的函式、標頭檔中的斷言、`p` 從不成立的蘊含式 `assert(!p || q)`。該執行的時限為 verify 執行所用的 CPU 時間（至少 3 秒）；verify 執行動用過第二個 SAT 求解器時為完整時限；失敗或被中止時，報告寫明 `not determined`。`verification.coverage: true` 讓它使用完整時限，並加上覆蓋率表

### harness 如何回報失敗（CBMC）

CBMC 在 `abort()`、`exit()` 與 `_Exit()` 處不出聲地結束路徑，也不理會 `main()` 傳回什麼，所以像測試驅動程式那樣回報錯誤結果的 harness 會讓一切都通過驗證。Lean C 把以下情況當作不成立的主張：`abort()`、傳給 `exit()` 與 `_Exit()` 的非 0 狀態、`main()` 傳回的非 0 值，在受保護標頭檔的輔助函式或巨集中也一樣；它們和失敗的 `assert` 一樣是反例。要排除某個輸入，包括 `malloc` 失敗之後（`malloc_may_fail: true`），請以 `exit(0)` 或 `return 0` 結束，或使用 `LEANC_ASSUME`。指向這三個函式的指標會被拒絕（`UNKNOWN`），因為 CBMC 不會回報經由它的呼叫。

列印不是主張：對只會列印的 harness，只有它所執行的程式碼的記憶體與算術檢查算數，報告假設（`inductive` 關卡的也一樣）中列出檢查類別的那一行會寫明錯誤的結果不會被回報（連這類檢查都沒有時為 `UNKNOWN`）。專案檔案定義 `NDEBUG` 時，會在有與沒有它的情況下各讀一次 harness：harness 的某一行，或它會執行到的受保護標頭檔函式的某一行因此不同時為 `UNKNOWN`（少的是直接寫在 `main()` 裡的 `assert()` 時為 `TOOL_ERROR`），因為那裡的 `assert()` 什麼也不檢查。`inductive` 關卡以同樣方式檢查最後的 `return` 的值；`exit` 等函式在那裡仍是 `ERROR`

### 結尾沒有 `return` 的函式（CBMC）

有傳回值的函式，若有執行到達它的右大括號而沒有 `return`（忘了 0 的 `sign()`、沒有 `default` 的 `switch`），呼叫就得不到值：CBMC 取任意值，編譯後的程式取暫存器裡剛好有的值，而 UBSan 與 clang 的警告都不會回報每一種情況。由 CBMC 在右大括號處（`main()` 的除外）以及沒有值的 `return;`（`-Wno-return-type` 允許它）處判定，範圍是原始檔、受保護標頭檔與 harness：關卡為 `UNKNOWN`，並寫明函式與行號。請讓每條路徑都傳回值，或讓 harness 假設不會走那條路徑

### 無函式本體的函式（CBMC）

允許：`nondet_*`、`__CPROVER*`、`__builtin_prefetch`、`__builtin_expect`。其他無函式本體的被呼叫函式會使 `cbmc` 無法通過：`<immintrin.h>` 背後的 SIMD builtin，以及完整性關卡允許、但 CBMC 沒有模型的 `memchr`、`strnlen`、`strstr`、`fputc`、`putc`。路徑中對名為 `return_value_<f>` 的變數（`f` 為這類函式；CBMC 存放呼叫回傳值的暫存變數，程式中同名的變數也算）有賦值的違規是 `unmodelled-callee` 診斷，不是反例，不論失敗的檢查是否依賴該值。這條規則看的是路徑而不是資料流：以 CBMC 5.95.1 實測的寫法中，只有捨棄回傳值的呼叫（`f();`）和把呼叫賦給與函式回傳型別相同的一般變數（`x = f();`）不寫入該暫存變數，單靠這樣的呼叫不會使違規變成診斷；宣告時初始化（`int a = f();`）、帶型別轉換的賦值、賦給成員、陣列元素或經指標賦值、用於運算式、作為引數以及 `return f();` 都會寫入。CBMC 自己針對這類函式回報的 `<caller>.no-body.<callee>` 屬性違規也是同一診斷。其他違規仍是反例。沒有反例時關卡為 `INCONCLUSIVE`（狀態 `UNKNOWN`）：把呼叫改寫成一般 C 才能得到判定。寫成 `extern inline` 的函式本體在 CBMC 中對其他檔案不存在；訊息會指出它的位置：請去掉那裡的 `inline`

### 未宣告的函式（CBMC）

CBMC 把對未宣告函式的呼叫視為回傳 `int`，因此未宣告的 `nondet_*` 輸入只會取到轉換成呼叫端型別的 `int` 值。`function 'f' is not declared` 警告是 `undeclared-function` 診斷，會使 `cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`）；違規仍是反例（上一列「[無函式本體的函式](#無函式本體的函式cbmc)」列為診斷的除外：未宣告的函式若沒有函式本體，同樣適用[上一列](#無函式本體的函式cbmc)）。`leanc.h` 宣告了 `nondet_int`、`nondet_uint`、`nondet_long`、`nondet_ulong`、`nondet_llong`、`nondet_size_t`、`nondet_char`、`nondet_uchar`、`nondet_short`、`nondet_bool`、`nondet_int32_t`、`nondet_uint32_t`、`nondet_int64_t`、`nondet_uint64_t`：其他 `nondet_*` 請在 harness 中以明確的回傳型別宣告（例如 `unsigned long long nondet_ulonglong(void);`）

### 隱式 int 宣告、移位位數（CBMC）

CBMC 5.95.1 會默默接受沒有型別說明符的宣告（`extern nondet_wide();`、`static nondet_b();`、區域的 `const e = ...`、沒有型別的 K&R 參數），並把它當成 `int`，因此這樣的輸入只涵蓋 `int` 的值。`cbmc` 關卡對每個前處理後的單元（包括可編輯程式碼）執行 `gcc -fsyntax-only -Wimplicit-int -Wmissing-parameter-type`（使用 CBMC 前處理時的 gcc 標準）。每條帶 `[-Wimplicit-int]` 或 `[-Wmissing-parameter-type]` 標記的診斷都是 `implicit-int` 診斷（列在 `details.implicit_int`），會使 `cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`）；違規仍是反例（「[無函式本體的函式](#無函式本體的函式cbmc)」一列列為診斷的除外）。

診斷 pragma 和系統標頭標記不能隱藏它。gcc 遇到語法錯誤會略過其後的內容，因此被驗證程式中任何帶原始碼位置的 gcc `error:` 同樣使 `cbmc` 無法通過：它是 `implicit-int-unchecked` 診斷，列在 `details.implicit_int_check.gcc_errors`。因此以下情況依設計為 `UNKNOWN`：harness 使用 gcc 不接受的 CBMC 專用語法（`__CPROVER_bool`、量詞、函式契約或迴圈契約）、沒有型別的 `_Alignas(T)`，以及 `-std=gnu89`/`-std=gnu90` 規格的程式碼或 harness 使用 gcc 的 gnu89 模式不接受的 C99 構造（如範本 harness 用到的 `for (size_t i = 0; ...)`，或 `restrict`）或隱式 int。

gcc 缺失、當掉，或失敗時沒有帶原始碼位置的錯誤，為 `TOOL_ERROR`；gcc 逾時為 `TIMEOUT`。`inductive` 關卡對 inductive harness 的兩份前處理文字（有無 `-DLEANC_VACUITY_CHECK`）執行同樣的 gcc 檢查，而且是在 Lean C 向其中插入任何內容之前；在那裡，帶標記的診斷或帶原始碼位置的 gcc `error:` 都是 `ERROR`（`TOOL_ERROR`），所以 inductive harness 同樣不能使用 gcc 不接受的 CBMC 專用語法。兩個關卡中，只要 CBMC 建置把 `char` 當成無號，gcc 就會收到 `-funsigned-char`，因此關於 `char` 的 `_Static_assert` 在兩個工具中讀法相同。同一次執行也找出位數為負或不小於型別寬度的常數移位（`enum { SPAN = 1 << 32 }`）：在列舉常數、case 標籤或陣列大小中，CBMC 不回報任何問題並算出 0，而 clang 得到 `INT_MIN`。

每條帶 `[-Wshift-count-overflow]` 或 `[-Wshift-count-negative]` 標記的 gcc 診斷都是 `shift-count` 診斷（列在 `details.implicit_int_check.shift_counts`），會使 `cbmc` 無法通過，即使該程式碼從不執行；定義在運算元之內的 enum 中的移位（`sizeof(enum { A = 1 << 3 })`）也一樣，因為 gcc 不檢查它。請對更寬的常數移位（`1ull << 32`）或減小位數。只報告 gcc 帶標記的行：只寫參數名稱而沒有型別的原型（`long f(x);`）只得到不帶標記的 gcc 警告，不會被報告。合法的顯式 `int nondet_x(void);` 仍只涵蓋 `int` 的值：harness 即規格

### 會指定的 harness 條件

`assert(rc = E)` 與 `LEANC_ASSUME(n = 8)` 會改寫物件而不是比較它：`E` 非零時斷言永遠不會失敗，而假設把 `n` 固定為 8。harness 或任何不可編輯的標頭檔中出現這種條件時，`cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`，原因代碼 `harness_condition_assigns`；反例照常回報），在 inductive harness 中則是 `ERROR`。來源：[上一列](#隱式-int-宣告移位位數cbmc)那次 gcc 執行的 `-Wparentheses`（任何直接當作真值使用的指定：`assert`、不加括號就傳遞引數的巨集、`if`、`while`、`for`）、CBMC 自己的警告，以及前處理文字中最外層運算子是 `=` 或複合指定的 `LEANC_ASSUME`、`__VERIFIER_assume`、`__CPROVER_assert`、`__CPROVER_precondition`、`__CPROVER_postcondition` 與 `__CPROVER_cover`。

指定轉換為 `_Bool` 時 gcc 給出同一個警告，因此以下陳述式雖然不是條件也會被拒絕：`n` 為整數時的 `flag = n = 0` 與 `_Bool ok = n = 1`、回傳 `_Bool` 的函式中的 `return g = v;`、參數為 `_Bool` 時的 `need(n = 0)`。有意的指定只要自成一個陳述式，或明確比較其值，就能通過：`LEANC_ASSUME((x = nondet_int()) > 0)`、`assert((p = next(it)) != NULL)`、`flag = (n = 0) != 0`。不偵測：自帶括號的 `assert((rc = E))`、給引數加括號或取反的檢查巨集（`assert((c) && "msg")`、`if (!(c))`）、指定外面的型別轉換或逗號運算子、`assert(rc |= 1)`、位於條件更內層的指定（`n == 8 && (n = 8)`）、`++` 與 `--`、參數不是 `_Bool` 的 helper 函式（`void check(int ok)` 與 `check(rc = E)`）、會寫入的 helper 函式、`__builtin_choose_expr` 之內對列舉物件或位元欄位的指定、`assert`、`if`、`while` 或 `for` 中對 `_Atomic` 物件的指定、名稱帶括號的內建函式（`(__VERIFIER_assume)(n = 4)`；此時報告會寫明假設未列出）

## Lean C 補上的檢查

### CBMC 漏掉的檢查

CBMC 5.95.1 會漏掉其檢查類別所承諾的一部分錯誤；Lean C 對每個運算子與算術型別與 clang 的 sanitizer 逐一比對，並把缺少的檢查加入 CBMC 讀取的文字。在每個規格中：

- 離開成員陣列或二維陣列一列、但仍在物件內的索引（`table.cell[-1]`、`grid[r][-1]`、`p->cell[4]`；經由指標時，struct 的最後一個陣列只有在長度為 `[]`、`[0]` 或 `[1]` 時才可以比宣告的長），
- 向量之外的索引，
- 由 0 往下迴繞的 `size_t` 索引（CBMC 把它當作負數而接受：`n` 為 0 時的 `own[n - 1]`），
- 落在陣列外的位址 `&t[i]`，
- 函式庫函式讀寫超出其引數所來自的成員陣列或一列的末端（`strcpy(p->nick, name)`、`memcpy(p->key, s, n)`、`strlen(p->code)`，表格已滿時的 `strcpy(p->names[n], name)`；
  - 經由 `?:`、區域指標 `char *at = p->nick;`、參數（`set(p->nick, name)`）或函式傳回值（`strcpy(place(p), name)`）也一樣，程式存在 struct、陣列或靜態變數中，或經由函式指標傳遞的指標（`strcat(cursor->at, name)`、`strcpy(team->first->name, name)`）也一樣，而這種程式把 `strcat` 或 `strncat` 本身當作函式指標使用時會被拒絕（`ERROR`，`operand-types`），由 struct、一列（`&names[i]`）或單一成員的位址，或以 `offsetof` 做出的字元指標可能到達 `strcat` 或 `strncat` 時也一樣：請直接寫陣列本身，`p->name` 或 `names[i]`；
  - struct 的最後一個陣列長度為 `[]`、`[0]` 或 `[1]` 而該 struct 之後還有其他資料時，對它的 `strcat` 與 `strncat`，以及同一次呼叫中編號相差 16 的兩個陣列引數，也會被拒絕；
  - 而若某個陣列由另一個存起來的指標所標記的陣列末端開始，或與一個較短的已存陣列（union 的兩個成員）由同一處開始，經由存起來的指標對它做的正確 `strcat` 也會被回報，對函式由其參數（第一個成員）轉成的 struct 所做的（`owner_of(p->name)->city`）也一樣：請在該呼叫中直接寫出陣列名稱；
  - CBMC 對這種程式約需多六成的時間；
  - memcpy 與 memset 也以成員為準，因此要以一次呼叫清除多個成員時，請寫 `(char *)p + offsetof(struct s, first)`；
  - 同一表格的整列可以一起搬移；
  - 像 `container_of` 那樣由成員算回的 struct 指標代表整個 struct），
- 這樣的指標在其陣列之外讀寫的元素（`at[i]`、`*at++ = c`、`item->price`，也包括 `&item->price`；指向一列的指標可以走過整個表格；存在記憶體中或經過 struct 指標的指標在此不追蹤：要找出那樣的越界，請在 harness 中斷言下一個成員），
- 浮點數除以 `-0.0`，
- CBMC 丟棄其值的運算式（只有 `default` 的 `switch`、`return (void)t[i];`、傳給 `__builtin_prefetch` 的位址：預取超出陣列末端也會被回報，因為該位址在 C 中未定義），
- 以及位元組既非 0 也非 1 的 `_Bool`（union 的成員，或在轉換 `_Bool *` 的原始檔中的 `_Bool`；`*(_Bool *)&byte`；在宣告為 `inline` 而不帶 `static` 的函式中，只要任一原始檔或 harness 轉換它就檢查；如果其他型別的位元組可能進入 `_Bool`，就檢查程式中的每個 `_Bool`，包括結構成員：`memcpy(&message, wire, sizeof message)`、`(const struct frame *)bytes`、經由 `void *` 寫入位元組的函式。harness 若讓這樣的旗標保持任意值，請用 `nondet_bool()` 給值；只把結構當作位元組讀取，或經由 `void *` 只傳遞同一種結構的程式碼不需要）。

程式會執行到的標頭檔或 harness 中的組合語言敘述使關卡為 `UNKNOWN`（`cbmc-limit`），因為 CBMC 略去它的作用；文字為空的屏障、`pause`、`nop` 與記憶體柵欄可以接受，沒有人呼叫的函式也可以。規格要求該類別時：`unsigned-overflow`：無號數的 `-x`（CBMC 自己的檢查對 0 以外的每個 `x` 都通過；`-1u` 也是迴繞，請寫 `UINT_MAX` 或 `~0u`）；`conversion`：放不進位元欄位的值、由位元欄位讀入較小型別的值、轉換為列舉型別的值、窄無號物件的 `++` 與 `--`；`nan`：0 乘以無限大；`float-overflow`：變成無限大 `float` 的 `double`；`enum-range`：經由指標讀取的列舉成員。

出錯時是反例。在這樣的規格中因無法加入檢查而拒絕（`ERROR`，`operand-types`）：位元欄位的 `++`、`--` 或 `+=`（`conversion`；請寫 `s.n = s.n + 1`）、`x *= y`（`nan`）、`float` 與 `double` 的 `f += d`（`float-overflow`）、`offsetof(struct s, m[i - 1])`（`unsigned-overflow`）。完整的表見規格格式（CBMC 檢查類別）

## CBMC 與編譯器讀到相同的文字

### 進入的檔案（CBMC）

對每個可編輯原始檔，該關卡還會以編譯關卡的選項（與 integrity 相同）加上 `-dI -H -fshow-skipped-includes` 執行 `clang -E`，於是 clang 會在文字中標出每條 include 指令，並列出每條指令解析到的檔案，包括因已引入而略過的檔案。該關卡依序把這些 include 與 `cbmc --preprocess` 文字進入的檔案（linemarker 旗標 1；只有 `<built-in>`、`<command line>` 與 `<command-line>` 不算檔案）比較。每個路徑都從快照（工具的工作目錄）解析；經由 `/proc` 或 `/dev` 的路徑（例如 `/proc/self/cwd/...`）無法依工具看到的方式解析，為 `ERROR`。

快照中的檔案以專案路徑計入，其他檔案以完整路徑計入，位於快照、執行目錄與專案根目錄之外的系統標頭檔會被略去（clang 與 gcc 各帶一份）。clang 進入的每個檔案都必須是 CBMC 的 gcc 接下來進入的檔案。在 clang 因同一檔案已引入而略過的地方，gcc 可能會再次進入該標頭檔（gcc 按目錄查找 include guard）；只有當這次進入沒有輸出文字，且該單元的專案檔案中沒有 `??/` 或 `??=` 三字元組或原始字串常值（兩個前處理器的讀法不同）時，才略去這次進入。其他情況都在任何 CBMC 執行之前即為 `ERROR`（`TOOL_ERROR`）：改變 clang 所進入專案檔案的、CBMC 未收到的引入搜尋選項（`-iquote`、`-isystem`、`-idirafter`、`-F`、`-iprefix` / `-iwithprefix`、`-fms-compatibility` 等）、module map 或 gcc 略過的標頭檔，否則會讓 CBMC 檢查與 clang 編譯的不同的文字。只有在該單元的專案檔案都不自行寫入行標記時，工具的輸出才顯示它們讀了哪些檔案，因此這類檔案中的 `#line`、GNU linemarker 或 `??=` 三字元組為 `ERROR`。

在含 `cbmc` 或 `wp` 的規格中，作為引入搜尋路徑的檔案（header map：clang 會讀取，gcc 會忽略）是 integrity `ERROR`。以 `<` 開頭或含控制字元的規格路徑會被拒絕，`compile.flags` 也不得含 `-working-directory`，因為該比較從工具的輸出讀取檔名。`inductive` 關卡需要 `cbmc`，並會再次前處理每個可編輯原始檔；其文字必須與 `cbmc` 關卡檢查過的文字（`build/cbmc/verify/`）逐位元組相同，否則為 `ERROR`，因為兩個關卡之間前處理器能看到的檔案可能已改變；由「[列舉、位元欄位、union（CBMC）](gate-cbmc-c-code.zh-Hant.md#列舉位元欄位unioncbmc)」一列轉換的單元隨後編譯 `cbmc` 關卡轉換後的副本

### 程式文字（CBMC）

該關卡隨後比較文字本身：對每個可編輯原始檔和 harness，比較 clang 的文字與 `cbmc --preprocess` 文字中屬於專案檔案的行。harness 由 `clang -E` 讀取一次，使用編譯選項、該標準的 gnu 變體、`-D__CPROVER__` 與 Lean C 的引入目錄，它進入的檔案也依[上一行](#進入的檔案cbmc)比較。記號相同即為一致；以下寫法視為相同：值與型別相同但寫法不同的數字（`2147483647` 與 `0x7fffffff`，兩個編譯器的 `DBL_MAX`）、glibc 的 `assert` 展開成的兩種形式（不比較它的文字引數），以及 `#pragma clang diagnostic` / `#pragma GCC diagnostic` 行。其他差異只有在 clang 把兩份文字編譯成相同的程式碼時才接受：`-O1`、不跑最佳化 pass 的 LLVM IR，帶 address、未定義行為與整數 sanitizer 的檢測程式碼。做這項比較時，每個 `assert` 都寫成同一種形式，並從兩份文字中去掉只供最佳化器參考、CBMC 會忽略的屬性（`always_inline`、`noinline`、`cold`、`hot`、`leaf`、`malloc`、`alloc_size`、`returns_nonnull`）。

專案檔案寫出非 `static` 的 `inline` 函式（clang 可能不輸出其函式本體），或文字寫出 `no_sanitize` 時，程式碼無法比較，差異仍是差異。若專案檔案定義或取消定義了一個巨集（即使在兩個工具都不進入的分支裡），而專案之外的標頭檔在其後讀取它（`<stdint.h>` 之前的 `__uint16_t`），也要求相同的程式碼；`_GNU_SOURCE` 等特性測試巨集與 `NDEBUG` 除外。專案檔案提到的函式對其中一個工具是另一個函式庫函式時，也要求相同的程式碼：有 `_GNU_SOURCE` 時 `strtol` 就是能讀 `0b1` 的 `__isoc23_strtol`，所以只對 clang 定義該巨集的標頭檔會被拒絕。否則該關卡不能通過：結果是 `INCONCLUSIVE`（`UNKNOWN`，原因代碼 `project_text_differs`，列在 `details.project_text`），原因會說明為何沒有接受（程式碼不同、編譯失敗或逾時），而反例仍是反例。

常見原因是受保護標頭檔或 harness 檢測 `__clang__`、`__GNUC__`、`__STDC_VERSION__`、`__OPTIMIZE__`、`__CPROVER__` 或 `__has_include`，或含有三字元序列；規格定義了 `NDEBUG`（CBMC 從不收到它）而可編輯程式碼使用 `assert` 是另一種原因。`inductive` 關卡以同樣方式比較它的 harness，有差異時為 `ERROR`（編譯逾時則為 `TIMEOUT`）

### 共用定義（CBMC，C）

受保護標頭檔可以定義具有外部連結的函式或物件，而 harness 與可編輯程式碼都會編譯它。CBMC 對所有單元只保留一個函式本體，原生測試驅動程式也可能綁定到可編輯程式碼的那一份。`cbmc` 關卡在每個單元的符號表中比較這類定義的型別與值，並追蹤它使用的檔案內區域名稱與型別；對兩個可編輯檔都定義的函式也是如此。出現差異，或其中一個檔案的其他程式碼也使用它所用的非 `const` 檔案內區域物件（或指向非 `const` 複合字面值的檔案內區域物件）時，關卡不會得到 `PASS`（`ERROR`，規則 `shared-definition-differs`，`details["shared_definition_problem"]`）；反例仍會回報。若可編輯檔輸出受保護標頭檔的 `inline` 函式，而其函式本體用到該檔案宣告的檔案內區域名稱、非 `const` 的檔案內區域物件（不論其他程式碼是否使用；`static const char *names[]` 是，`static const char *const names[]` 不是），或無法判斷來源或 `const` 的檔案內區域名稱（以 `##` 組成的名稱、只透過 typedef 得到的 `const`），完整性關卡回報 `SYMBOL_OVERRIDE`。標頭檔宣告的陣列沒有大小，而可編輯檔在引入該標頭檔之前就定義了它的大小，也算作差異；請在 `#include` 之後定義。在標頭檔中使用 `static inline` 可避免這兩種情形

### CBMC 前處理選項（CBMC）

`cbmc --preprocess` 會把它的選項（`-I`、`-D`、原始檔路徑）交給 shell 命令列，所以其中某些字元可以改變該命令，使 CBMC 檢查的文字與 clang 編譯的不同。`cbmc` 與 `inductive` 關卡每次執行 `cbmc --preprocess` 之前，每個參數都只能由字母與數字（任何文字系統，含其組合符號）、`_ @ % + = : , . / - ~` 和空格字元（不含 tab 與換行）組成，且不能以 `~` 或空格開頭。這涵蓋 `compile.defines`、`compile.flags` 中的 `-D` 與 `-I`、`sources.include_dirs`、原始檔與 harness 的路徑，以及 Lean C 自己的 include 目錄。出現其他字元時不對該單元執行 CBMC，該關卡為 `ERROR`（`TOOL_ERROR`）；`cbmc` 關卡另給 `cbmc-shell-text` 診斷，`inductive` 關卡只在摘要中指出該參數（只有 inductive harness 的路徑含有這種字元時，拒絕的是 `inductive` 關卡），`leanc spec review` 和 `spec approve` 則把 harness 顯示為 `NOT READ`。

代價：`LIMIT=(4 * 2)`、`AREA=2*3`、`SQUARE(x)=((x) * (x))` 這類值，雖然 CBMC 目前讀得正確，也會被拒絕；請寫成 `LIMIT=8`，或在受保護標頭檔中 `#define` 該巨集；路徑則請重新命名檔案或目錄，若是 Lean C 自己的路徑則請移動 Lean C

### `#pragma CPROVER`（CBMC）

不論 `#pragma CPROVER check push` 及其後的 `#pragma CPROVER check disable "bounds"` 出現在單元的什麼位置，CBMC 5.95.1 都會執行（前面沒有 push 的 disable 會讓它當掉）：受保護標頭檔中、harness 中、一行裡其他記號之後，甚至在它忽略的屬性內的兩個引號之間。此後的程式碼就不再做所指名的檢查。`cbmc` 關卡在任何 CBMC 執行之前，在 `cbmc --preprocess` 為每個單元（每個可編輯原始檔和 harness，包括 vacuity 文字）輸出的文字中尋找連續的 `#`、`pragma`、`CPROVER`（之間只允許 CBMC 接受的空白）。

命中即為 `cprover-pragma` 診斷，`cbmc` 為 `ERROR`（`TOOL_ERROR`）。尋找時不略過字串常值，所以拼出該 pragma 的常值也會被拒絕；harness 也不能為自己的程式碼使用該 pragma：harness 含入可編輯檔案時，CBMC 可能保留 harness 那份函式副本。`leanc spec review` 和 `spec approve` 以同樣方式讀取 harness，所以帶有該 pragma 的 harness 會顯示為 `NOT READ`

### `__CPROVER_` 名稱（CBMC）

verify 執行之後，前處理單元的 `cbmc --show-symbol-table`（若之後有 vacuity 執行則用 vacuity 單元，因為只在探針位置使用的名稱在 verify 單元中未被使用而被丟棄）中不能有位於原始檔裡、名稱以 `__CPROVER_` 開頭的符號（函式、參數、區域變數、全域變數、typedef；看基本名稱或最後一個 `::` 部分）。參數 `void (*__CPROVER_assert)(int, const char *)`、這種型別的區域變數或 `__CPROVER_assert` 的定義，會讓 `LEANC_REACH`、`LEANC_ASSUME` 與 Lean C 插入的檢查呼叫 harness 程式碼；這樣的程式為 `ERROR`（`TOOL_ERROR`）。歸納關卡對它兩個建置的連結後符號表套用同一規則。區塊範圍內重新宣告內建函式也會被拒絕

## 在編譯後的程式上再試一次

### 原生重放（CBMC）

最後一步，只在該關卡將要通過時，把 CBMC 自己選出的輸入，以及之後改動過的副本，放到編譯後的程式中執行：[上一列](#未到達的程式碼cbmc) `--cover location` 執行的各條路徑，以及到達 `LEANC_REACH` 探針的路徑。讀取 union 中與指標共用位元組的數的程式會多一次短的 CBMC 執行（見[上面的位址一列](gate-cbmc-c-code.zh-Hant.md#溢位檢查浮點轉換舊式呼叫位址cbmc)），它的路徑排在最前。印出路徑的執行完成後，再執行一次，以 `--cover condition` 為斷言以外每個條件的兩種值各要一個輸入；這些輸入排在所有其他輸入之後，也沒有副本，因此不會佔去其他輸入的份額。此外不增加任何 CBMC 執行，除非印出這些路徑的執行在區塊清單完成之前就停止（時限，或 64 MiB 的輸出），或 CBMC 在建構路徑時回報錯誤：此時不印路徑再執行一次，但時間用盡時求解器仍在工作的情況除外（`verification.coverage: true` 會以完整時限再執行）。

已批准的 harness 以 clang 與 AddressSanitizer 編譯，並與以 `compile.flags`、AddressSanitizer 與 UndefinedBehaviorSanitizer 建置的可編輯原始檔連結；CBMC 選定的每個值（沒有參數的 `nondet_*` 函式、harness 中未初始化的變數、`malloc` 的內容、失敗的配置）依路徑的順序提供。CBMC 所選的輸入還會在以 `-fno-inline` 建置的第二個程式中再執行一次，因為內嵌會隱藏已結束變數的使用。`compile.flags` 含有最佳化等級時，每個執行到底的輸入與副本還會以完全照專案方式編譯的可編輯原始檔再執行一次（見「[sanitizer 建置](gate-sanitizer.zh-Hant.md#sanitizer-建置)」一列）；只在那裡失敗的檢查同樣得到 `UNKNOWN`。

Lean C 保存的各次執行的輸入有總量上限：每次執行讀取的輸入在約 2 KB 以內時，512 個副本都放得下；輸入太大而沒有保存的執行，其數量列在假設中。副本共 512 個。前 256 個替換一部分或全部的值：小的數、CBMC 所選值的相鄰值、型別的上下限、2 的冪、harness、原始檔與標頭檔中寫出的常數、同一次執行中先前讀到的值、隨機位元。隨機數由 harness 檔的雜湊值開始，因此兩次相同的執行會嘗試相同的副本；專案中寫出的常數越多，每個常數被嘗試的次數越少。其餘 256 個跟著程式所做的比較走（整數的比較、`switch`、`memcmp`、`strcmp` 與 `strncmp`，以及 UndefinedBehaviorSanitizer 對索引、位移與除數的檢查）：一個副本稍微改動一個輸入，Lean C 看哪些比較隨之改變，接下來的副本就得到使兩側相等或相差一的輸入值，中間經過加法、乘法、除法、位移、互斥或，或必須先相符的檢查碼時也一樣。

走到新的比較的副本成為其他副本的起點，除非它執行得很久。浮點輸入與浮點比較不在其中。沒有比較可以跟著走時，副本與前 256 個一樣產生。被 harness 的假設拒絕的副本會丟棄並計數；其餘每一個都在 CBMC 的結果涵蓋之內。填寫了 `malloc` 記憶體、而可編輯程式碼隨後從中讀到 0 與 1 以外的 `bool` 的副本同樣丟棄並計數：這種記憶體的位元組是在不知道其型別的情況下選出的。在這種輸入上斷言失敗或 AddressSanitizer 回報錯誤，表示 CBMC 與編譯後的程式不一致；UndefinedBehaviorSanitizer 回報錯誤，表示有 CBMC 沒有回報的未定義行為。

以 SIGABRT 之類的訊號結束、或以非 0 結束狀態結束的執行，與失敗的斷言相同。以上情況下該關卡都是 `INCONCLUSIVE`（`UNKNOWN`），並寫明輸入值、檔案與行號。CBMC 只用編譯後的程式不會有的值才到達某個 `LEANC_REACH` 時也一樣：CBMC 自己到達它的路徑在編譯後的程式中停在某個假設，而且沒有其他執行到得了那裡（harness 對位址作了假設，或 inductive harness 用到靜態儲存期的物件時不作此判斷，因為後者在那裡可以從任何值開始）。除此之外不改變判定。反例的輸入也會執行：反例的文字寫明編譯後的程式用這些輸入是否同樣失敗（這種執行顯示不出的失敗除外：記憶體洩漏、無號溢位、轉換），狀態仍是 `COUNTEREXAMPLE_FOUND`。

可編輯程式碼中的未定義行為，包括它所用標頭檔的巨集或 inline 函式裡的，即使編譯器照原意處理也算在內：由空指標算出的成員位址（手寫 `container_of` 中的 `&((struct node *)0)->link`；請改用 `offsetof`）、內容為任意位元組的 `bool`，包括 harness 沒有設定的 `malloc` 記憶體中的（請假設該位元組為 0 或 1，或以 `nondet_bool()` 設定該成員）、經由其他函式型別的指標呼叫函式（為 `qsort` 轉型的、參數帶有具體型別的比較函式）、未對齊的存取。harness 自己的程式碼中，只有 AddressSanitizer 的回報算在內。

harness 自己定義的系統函式（例如 `clock_gettime` 的替身）只供受測程式使用，重放本身從不使用；但如果 harness 定義了 AddressSanitizer 自己在 `main` 之前就呼叫的函式（`free`、`sysconf`、`getrlimit`、`atexit`），或由重放填寫其結果的 `malloc`、`calloc`、`realloc`，則不進行重放。驗證假設寫明有多少輸入與副本執行到 harness 結束、有多少副本是由比較選出的，以及其餘輸入為什麼沒有執行到底：路徑比 harness 先結束、某個假設不成立、時間用盡（每次執行 2 秒 CPU 時間、所有執行合計 10 秒，乘以 `--timeout-scale`；對等待不動的執行則是四倍的實際時間；建置程式的時間不計）、執行所需的記憶體超過 `tests.memory_mb`（有三次執行超過這些限制之後，不再啟動其他副本）、配置失敗，或某個值無法照 CBMC 的選擇提供（物件的位址、union、`long double`，或指定運算兩側都有呼叫，例如 `a[nondet_uint() & 7] = nondet_int()`，CBMC 與 clang 選擇的順序不同）。這是關於這些輸入的證據，不證明 CBMC 與編譯後的程式一致：需要特殊值才出現的差異仍可能漏掉。

只在 Linux 上、規格含有 `sanitizer` 關卡且可編輯程式碼可以執行（沙箱或 `--allow-unsandboxed`）時進行；harness 使用 `__CPROVER_assume` 與 `__CPROVER_assert` 以外的 `__CPROVER_` 函式，或其 `main(int argc, char **argv)` 讀取參數時不進行（`(void)argc;` 不算讀取；此時以 `argc` = 1 執行）；不進行時假設中寫明原因。`inductive` 關卡最後也對 inductive harness 做同樣的步驟：它的大小沒有實際上限，所以常常只有小的副本會執行；在那裡失敗的輸入也會結束只能修改迴圈契約的修復回合

### CBMC 也必須有的執行（CBMC）

再之後，也是最後一步：在 CBMC 的公式中尋找原生重放中執行到底的最多 16 次執行，`nondet_*` 的值相同，而且直到 harness 結束，它的斷言中的數值以及它的變數在每個 `LEANC_REACH` 處的數值也相同。CBMC 的結論涵蓋每一次執行，所以它沒有的執行表示它計算這個程式的方式與編譯後的程式不同，不論原因為何：`INCONCLUSIVE`（`UNKNOWN`），並寫明輸入，以及 CBMC 沒有算出的第一個數值、它的名稱與行號。例如無限大減無限大在 x86-64 上得到帶負號的 NaN，在 CBMC 中則不帶。程式從未設定的記憶體在 CBMC 中不加限制，但有兩樣東西 CBMC 是固定的，編譯後的程式則沒有規定：初始化之後結構的填充位元組與未命名的位元，以及位址。所以專案把結構或指標的位元組當作數值檢視時（`memcpy`、型別轉換、union），CBMC 沒有的執行會先在另一次編譯中重複 16 次，未設定的記憶體為其他值，堆疊、堆積與靜態物件位於其他位址。其中會改變的數值（例如這種位元組、複製到位元組緩衝區中的指標、指標的雜湊值）不比較，並寫在驗證假設中；其餘的再找一次。

由位址算出、16 次都相同的數值（例如它的最高位元）仍要比較：不要把它放在 `LEANC_REACH` 看得到的變數中。在這些執行中失敗的檢查與原生重放中失敗的檢查一樣回報。不比較的有：指標、`long double`、變數中的列舉、位元欄位與 union 成員、型別以 `typeof` 寫出的元素、陣列第 8 個之後的元素、一個探針處第 32 個或一次執行中第 128 個之後的數值，以及 harness 看不到的數值。這會多一次 CBMC 執行，時間大多為探針那次的一到三倍；預計超過其他執行 CPU 時間四分之一，或探針那次達到上限時略過。驗證假設寫明比較了多少次執行，或為什麼沒有比較。這是證據而不是證明：只涵蓋試過的輸入
