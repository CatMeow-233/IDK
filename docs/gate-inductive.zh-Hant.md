# `inductive` 關卡

[README](../README.zh-Hant.md) · [English](gate-inductive.md) · [简体中文](gate-inductive.zh-Hans.md) · **繁體中文**

opt-in 的 `inductive` 關卡用於迴圈太長、無法展開的函式。您為每個迴圈寫一份契約，CBMC 以歸納法證明該契約對任意輪數都成立。本頁說明如何啟用該關卡、它的 harness 與契約應該怎樣寫，以及判定的意義。規格的欄位見[規格格式](spec-format.md)（繁體中文）。

這些規則堵住了「關卡通過、但程式碼其實沒被真正檢查」的漏洞；仍未堵住的列在[限制](limitations.zh-Hant.md)中。它們都不會把失敗變成成功。

每一節原本是同一張表格中的一列，所以文中把各節稱為「列」；連結指出所指的是哪一節。

目錄：

- [啟用](#啟用)
  - [Inductive profile（opt-in，C）](#inductive-profileopt-inc)
  - [`inductive` 關卡（opt-in）](#inductive-關卡opt-in)
- [harness 與契約](#harness-與契約)
  - [inductive harness](#inductive-harness)
  - [inductive 建置](#inductive-建置)
  - [帶契約的迴圈改變了什麼](#帶契約的迴圈改變了什麼)
- [判定](#判定)
  - [inductive 判定](#inductive-判定)

## 啟用

### Inductive profile（opt-in，C）

**安裝**：除 `cbmc` 外不需要別的：Ubuntu 24.04 的套件就是 CBMC 5.95.1（唯一經過測試的版本），並附帶 `goto-cc` 與 `goto-instrument`

**規格**：受保護的 `inductive.harness`、可編輯的 `inductive.contracts`、`inductive.functions`（含 `target.function`），關卡 `inductive` 與 `cbmc` 並列

**對狀態的影響**：`cbmc` 也通過時為 `VERIFIED_INDUCTIVE`（exit 0）；永遠不會產生 `PROVED`；證明無法下結論時為 `UNKNOWN`，此時修復只能改契約檔

### `inductive` 關卡（opt-in）

在 `cbmc` 之後執行，前提是規格的 `gates` 列出 `inductive`；此時規格驗證器要求有 `inductive` 區段、`cbmc` 關卡以及 `verification.malloc_may_fail: false`。與 `cbmc`、`wp`、`lean` 一樣，它只在完整性關卡通過、並且受保護檔再次與批准比對之後執行。它需要 `cbmc`、`goto-cc` 與 `goto-instrument`（`LEANC_CBMC`、`LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT`），三者的版本行都恰好有一個 `(cbmc-X.Y.Z)` 標記，且都是同一個經過測試的版本（只有 5.95.1），`goto-cc` 必須以 gcc 身分執行（`gcc (goto-cc ...`）；否則為 `ERROR`。該關卡的每次工具執行（前處理、goto-cc、goto-instrument、兩次 CBMC 執行以及其間的性質清單）都受 `verification.timeout_s` × `--timeout-scale` 與 `verification.memory_mb` 限制；逾時就是 `TIMEOUT`，永遠不是部分通過。目標函式必須被 claim，這可能使關卡變慢（`examples/inductive_sponge`：verify 執行約 35 秒 CPU 時間，vacuity 執行約 11 秒）

## harness 與契約

### inductive harness

`inductive.harness` 受保護。它的 `main()`（只定義一次，且在該檔案中）以 `LEANC_ASSUME` 在任意狀態上假設狀態不變量，直接呼叫 claimed 函式，在呼叫之後斷言，並至少含有一個 `LEANC_REACH`。Lean C 對自己的副本插樁，以下每一項都是 `ERROR`：

- 某條路徑在 harness 的一次 claimed 呼叫之後又到達第二次 claimed 呼叫（由插入的斷言逐路徑檢查，因此沒有 claimed 函式會從另一個函式的結束狀態開始）；
- 在 claimed 呼叫之後出現 `LEANC_ASSUME` 或 `__VERIFIER_assume`（同一函式內靜態檢查，並逐路徑檢查），或在假設中呼叫 claimed 函式；
- 出現字串 `__VERIFIER_assume` 或 `__CPROVER_assume`（以 asm label 或 alias 屬性給函式取這個名稱）；
- claimed 函式以直接呼叫以外的方式使用，或從未被呼叫；
- 在函式本體中參考 `main`；
- 在進入 claimed 函式之前執行了可編輯原始碼中的任何函式（假設中的可編輯 predicate、setup 呼叫、claimed 呼叫的引數：每個可編輯函式都會被插入入口檢查）；
- `main()` 中除了唯一一個位於最後的頂層 `return` 以外的 `return`，或 `main()` 中的 `goto`；
- `main()` 中從最後一個 `LEANC_ASSUME`（沒有就從開頭）到第一次 claimed 呼叫結束之間的 `=`、複合指定、`++` 或 `--`，一般宣告 `T x = ...;` 的 `=` 除外；
- harness 翻譯單元或其標頭中使用 `exit`、`abort`、`_Exit`、`quick_exit`、`longjmp`、`raise`、`err`、`errx`、`verr`、`verrx` 或其他會結束或跳出路徑的名稱，即使只是作為函式指標值；
- harness 翻譯單元或其標頭中任何被 gcc 標記為沒有型別說明符的宣告，或 gcc 無法剖析的文字（[隱式 int 那一列](gate-cbmc.zh-Hant.md#隱式-int-宣告移位位數cbmc)的 gcc 檢查）；
- 會指定的條件（見[該列](gate-cbmc.zh-Hant.md#會指定的-harness-條件)）；
- harness 翻譯單元或其標頭中出現 CBMC 專用詞表中的詞（見 [inductive 建置一列](#inductive-建置)）；
- `leanc_` 名稱；
- 讀取 inductive 執行會保留其初始值的可編輯物件（const，或含 const 成分）；
- `#include` 可編輯原始檔；
- 有無 `-DLEANC_VACUITY_CHECK` 的兩次前處理結果除 `LEANC_REACH` 展開外還有差異。

不偵測：harness 的其他程式碼也會縮小涵蓋的狀態（宣告的初始值、最後一個 `LEANC_ASSUME` 之前的寫入、第一次 claimed 呼叫之後的寫入、包住斷言的分支、helper 函式；除 `__CPROVER_assume` 外，對 CBMC 內建函式的呼叫不會被列為假設，而 `__CPROVER_allocated_memory(0, 4096)` 會讓 CBMC 接受空指標解參考，這是在單一檔案上測得的），因此批准者必須審查整個 harness

### inductive 建置

該關卡只處理每個可編輯單元、harness（有無 `-DLEANC_VACUITY_CHECK` 各一次）及其複製模型的 `cbmc --preprocess` 輸出（`SOURCE_DATE_EPOCH` 與有界關卡相同）；stderr 上的 `PREPROCESSING ERROR` 行、不是有效 UTF-8 的輸出以及沒有該單元本身 linemarker 的輸出都是 `ERROR`。`inductive.contracts` 中的子句必須通過嚴格的文法（不允許呼叫、指定、`++` / `--`、`?:`、逗號、取址、`sizeof`、量詞，也不允許 `sources.editable` 中定義的巨集名或 `NULL`、`INT_MAX` 等標準巨集名；見 [docs/spec-format.md](spec-format.md)），只有其完全加括號的呈現結果會被插入，位置是契約所在行上寫出的那一個帶 `{` 迴圈本體的 `for` / `while` 迴圈；該迴圈本體中的每個 `goto` 也寫成 `{ ; goto out; }`，在 C 中意義相同，並避免 goto-instrument 5.95.1 讓正確的迴圈失敗（`loop_step_unwinding`）。其他位置，或無法編譯的子句（例如受保護標頭中的巨集名，在那裡不會被展開），都是 `contract_rejected`（`INCONCLUSIVE`）。

`goto-cc --verbosity 2` 先編譯可信單元（複製模型，然後是 harness），再編譯可編輯單元。連結各單元之前，Lean C 讀取每個單元單獨編譯後的符號表：可信單元（複製模型、harness 及其包含的標頭）與可編輯單元都定義的函式或物件為 `ERROR`，其中一個定義是 `static` 時、兩者來自同一標頭行時也一樣，因為 goto-cc 對每個名稱只保留一個定義且不輸出任何訊息（請為可編輯的那個改名，或不要把該定義放在雙方都會編譯的內容中；受保護標頭中定義、且 harness 與可編輯原始檔都包含的 C99 `inline` 函式會因此被拒絕，即使可編輯原始檔帶有它的 `extern inline` 宣告）。

每個單元的符號表會先被檢查：定義位置不指向任何檔案的函式或物件（只有 `#line 1 "<reference>"` 這樣的行指示才會把定義放在那裡）為 `ERROR`，除非它是 CBMC 5.95.1 自己定義的 28 個物件之一；位於這種位置、名稱帶 `__CPROVER_` 前綴的參數或區域變數也是 `ERROR`，因為把名稱綁定到單元的檢查和拒絕宣告 `__CPROVER_` 名稱的檢查都是依檔案讀取符號的。基於同樣的原因，在編譯任何內容之前還會檢查每個可編輯單元和 harness 的前處理文字：位於名稱為空、或以 `<` 或反斜線開頭的行標記之下的文字，以及任何不是位於前處理器所寫的行標記、`#pragma` 或 `#ident` 行開頭的 `#`，都是 `ERROR`（CBMC 5.95.1 還接受前面有空白、位於行中間、或帶 `line` 字樣的行標記；在這種位置重新宣告內建函式，例如在 `#line 1 "<built-in-additions>"` 之後寫 `void __CPROVER_havoc_slice(void *, unsigned char);`，會改變 CBMC 轉換其呼叫引數的方式，而任何符號檢查都看不到它）。該文字中的 `#pragma CPROVER` 行同樣是 `ERROR`，不論它來自哪裡（前處理器會把 `_Pragma` 運算子寫成這樣的行）：受保護標頭檔中的 `#pragma CPROVER check push` 加 `#pragma CPROVER check disable "bounds"` 會讓 CBMC 對包含它的每個單元的其餘部分關閉邊界檢查，而完整性關卡的 pragma 規則只讀可編輯程式碼。

在編譯任何內容之前，每個可編輯單元和 harness 的前處理文字（包括標頭，不含字面值）不得含有 CBMC 5.95.1 讀作關鍵字或不帶任何訊息地丟棄、而 gcc 與 clang 讀作一般名稱的詞：`__CPROVER_` 關鍵字（`__CPROVER_thread_local`、`__CPROVER_bool` 等）、`__declspec`、`_declspec`、`__offsetof__`、單獨的 `offsetof`、`__cdecl`、`__cdecl__`、`_cdecl`、`__stdcall`、`_stdcall`、`__fastcall`、`_fastcall`、`__thiscall`、`__vectorcall`、`__clrcall`、`__w64`、不是作為屬性名稱的 `__aligned` / `__aligned__`、gnu89/gnu90 規格中的 `restrict`、建置標準不是 gnu 標準的規格的可編輯單元中的 `asm` 與 `typeof`（編譯器在那裡讀作名稱，CBMC 總是讀作關鍵字），以及任何其他沒有被呼叫的 `__CPROVER_` 名稱；出現這樣的詞為 `ERROR`（名為 `__CPROVER_thread_local` 的 `typedef` 會讓所宣告的輸入在 CBMC 中變成 `int`，名為 `__w64` 的欄位會從結構中消失）。

CBMC 5.95.1 以不同於 gcc 與 clang 的大小、對齊或精度處理的型別字詞在同樣的文字中也是 `ERROR`：`__bf16`（CBMC 當作 IEEE 半精度）、`_Float32x`（4 位元組而不是 8）、`_Float64x`（8 而不是 16）、`__float80`、`_Float128x`、`_Decimal32`、`_Decimal64`、`_Decimal128`，以及 `_Complex`、`__complex__`、`__complex`（CBMC 中對齊為 1，所以含有它的結構佈局不同）。依設計這也會拒絕誠實的專案：glibc 在 `_GNU_SOURCE` 下於 `<stdlib.h>`、`<math.h>` 和 `<wchar.h>` 中宣告 `_Float32x` 與 `_Float64x` 函式，`<immintrin.h>` 使用 `__bf16`，`<complex.h>` 與 `<tgmath.h>` 使用 `_Complex`；這樣的專案得不到 inductive 判定。

harness 中的 `long double` 也是 `ERROR`，依據是「[兩個前端讀法不同的字](gate-integrity.zh-Hant.md#兩個前端讀法不同的字)」一列。在連結後的符號表中，每個可信符號都必須仍綁定到它自己的定義，不得存在 `<可信名稱>$link<N>` 重新命名（兩個 static 之間也一樣：請為可編輯的那個改名），可編輯檔中的符號不得命名為 `leanc_...`，原始檔中也不得宣告 `__CPROVER_` 名稱；否則為 `ERROR`。goto-cc 的 `function 'f' is not declared` 警告是 `undeclared_function`（`INCONCLUSIVE`）。之後執行 `goto-instrument --dfcc main --apply-loop-contracts`（從不使用 `--loop-contracts-file`，也從不省略 `--dfcc`）；harness 與 CBMC 函式庫之外仍沒有契約的迴圈是 `loop_without_contract`（`INCONCLUSIVE`），且不執行 CBMC。`memcpy`、`memmove` 與 `memset` 被替換為模型：檢查來源與目的範圍（`memcpy` 還檢查不重疊），然後讓目的內容變成任意值；非 const 的 static 物件從任意值開始；記憶體配置永不失敗

### 帶契約的迴圈改變了什麼

CBMC 5.95.1 證明迴圈契約時，從一個狀態出發，其中它看到會改變的每個物件都是任意值。它會漏掉一些，所以下列情形由 Lean C 自己處理。大小不是常數的範圍 `__CPROVER_object_upto(p, n)`，其最後一個元素曾保留舊值：Lean C 提供讓該範圍變為任意值的函式，並且該函式檢查自己的結果（檢查失敗時為 `contract_rejected`：此時請直接寫該陣列，例如 `m[row]`）。在下列情形，該關卡在任何證明之前就是 `INCONCLUSIVE`：帶契約的迴圈直接或間接呼叫的函式含有非 const 的靜態區域變數（請在檔案作用域宣告它，並列入 `assigns`），或名為 `nondet...`、`__VERIFIER...`、`_assert`、`_wassert`；它呼叫 harness 中含有迴圈的函式（`loop_without_contract`：CBMC 不會拿該迴圈的寫入與 `assigns` 比較；請不用迴圈來寫該函式；`do { ... } while (0)`，包括巨集裡的，只有含 `break` 或 `continue` 時才算迴圈，可編輯程式碼中也一樣）；變數名稱以 `$object` 結尾；程式碼透過可能是任意位址的指標寫入，例如 `assigns` 某一項涵蓋的指標（此時 CBMC 可能不改變任何物件），或透過它多次讀取而各次讀取的值可能不同（此時 CBMC 可能讓它們得到同一個值）；請不要把指標列入 `assigns`，改為移動索引，或讓每次迭代在指標或記憶體改變之前完成所有讀取。

CBMC 還會丟掉緊接在迴圈之前的跳躍（`if (c) { while (...) } else ...` 曾丟掉 `else` 分支），所以 Lean C 把每個迴圈放進獨立區塊，前面有一個恆成立的假設，並在事後檢查連結後的程式。在第一輪就結束的內層迴圈，曾沒有與外層的 `assigns` 比較：現在外層子句必須涵蓋內層的每一項，外層迴圈所呼叫函式中的迴圈也一樣。`assigns` 中的位元欄位是 `contract_rejected`（請寫整個 struct：`*c`）；迴圈寫入可能跨到下一個位元組的位元欄位（從第 4 位元開始的 8 位元）時，`assigns` 必須涵蓋整個 struct。

可編輯程式碼與子句不能使用 `lean_c_` 開頭的名稱。引數比函式宣告的參數多的呼叫（`...`），若該函式寫入或呼叫任何東西，則為 `INCONCLUSIVE`：DFCC 會丟掉它的可寫清單。帶契約的迴圈不能配置或釋放記憶體；訊息會說明，也會對 `_Bool`、離開內層迴圈途中改變的變數、從迴圈中呼叫自己的函式指出解決辦法

## 判定

### inductive 判定

verify 執行是 `cbmc dfcc.goto --no-library <checks> --retain-trivial-checks --unwind U --unwinding-assertions --no-self-loops-to-assumptions [--object-bits N] --json-ui`，其中 U = max(`verification.unwind`, 最長的 assigns 清單 + 2)，且只有強制檢查類別（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、`undefined-shift`）：從任意狀態出發，合法的模運算與洩漏沒有意義，因此 `verification.checks` 與 `contract.safety` 的類別只保留有界結果。每個契約都必須對應恰好一個 CBMC 迴圈，且該迴圈具備全部五個類別 `loop_invariant_base`、`loop_invariant_step`、`loop_decreases`、`loop_assigns`、`loop_step_unwinding`（否則為 `ERROR`）；完全沒有這些性質的契約（其迴圈無法從 harness 到達）是 `contract_rejected`。

vacuity 執行不帶檢查選項，也不帶 `--no-self-loops-to-assumptions`，而且只判定探針：`--show-properties` 列出同一程式的性質，其中每個探針以 `--property` 選取（清單無法解析，或選取的探針沒有結果，為 `ERROR`）。它必須到達每個 `LEANC_REACH` 位置、每個 claimed 函式入口的 `leanc_function:<f>` 探針、每個帶契約迴圈本體開頭的 `leanc_loop:<file>:<line>` 探針（內層迴圈取外層迴圈的後續輪次，所以 `for (j = 0; j < i; j++)` 沒有問題），以及每次 claimed 呼叫之後的 `leanc_return:<f>` 探針；不可達的探針是 `vacuous_harness`。

不成立的性質給出 `INCONCLUSIVE` 與原因代碼：`inductive_step_failed`、`suspected_non_termination`（decreases 子句，位於該迴圈）、`unwind_insufficient`、`unmodelled_callee` 或 `property_unproved`。這些失敗的 kind 是 `unproved`，永遠不是反例，因為每次 claimed 呼叫與每個迴圈都從任意狀態開始，而真實執行可能永遠到不了那個狀態。無法判定的性質、違反 harness 規則，或 CBMC 的性質清單中缺少 harness 斷言，都是 `ERROR`。該關卡的結果是 `PASS`、`INCONCLUSIVE`、`TIMEOUT` 或 `ERROR`，永遠不是 `FAIL`。在這些執行旁邊，CBMC 還會不帶契約檢查同一個連結後的程式，每個迴圈在 `verification.unwind` 處截斷，最多約 10 秒：在那裡失敗的檢查是一次真實的執行，因此取消成功；沒有答案則不改變任何事。必要的 `PASS` 加上 `cbmc` `PASS` 得到 `VERIFIED_INDUCTIVE`，它陳述的範圍列在 `assumptions` 中
