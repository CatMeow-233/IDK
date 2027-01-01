# `integrity`（完整性）關卡

[README](../README.zh-Hant.md) · [English](gate-integrity.md) · [简体中文](gate-integrity.zh-Hans.md) · **繁體中文**

`integrity` 關卡在其他工具執行或判定可編輯程式碼之前先讀取它。它拒絕會讓後面的檢查看到「另一個程式」的程式碼：取代函式庫函式、呼叫不允許的函式，以及各工具讀法不同的 C 寫法。本頁逐條說明規則、違反時看到什麼，以及應該改寫成什麼。

這些規則堵住了「關卡通過、但程式碼其實沒被真正檢查」的漏洞；仍未堵住的列在[限制](limitations.zh-Hant.md)中。它們都不會把失敗變成成功。

每一節原本是同一張表格中的一列，所以文中把各節稱為「列」；連結指出所指的是哪一節。

目錄：

- [其他關卡何時執行](#其他關卡何時執行)
  - [完整性未通過](#完整性未通過)
- [程式碼的寫法](#程式碼的寫法)
  - [堆疊框大小](#堆疊框大小)
  - [三字元序列](#三字元序列)
  - [型別選擇與隱藏呼叫](#型別選擇與隱藏呼叫)
  - [兩個前端讀法不同的字](#兩個前端讀法不同的字)
  - [預先定義的巨集](#預先定義的巨集)
- [函式與物件的名稱](#函式與物件的名稱)
  - [外部符號（C）](#外部符號c)
  - [函式庫函式（C）](#函式庫函式c)
  - [驅動程式的定義（C，Linux）](#驅動程式的定義clinux)
  - [物件或函式的第二個名稱](#物件或函式的第二個名稱)
- [檔案與編譯器選項](#檔案與編譯器選項)
  - [快照時間](#快照時間)
  - [只讀已批准檔案](#只讀已批准檔案)
  - [`compile.flags`](#compileflags)

## 其他關卡何時執行

### 完整性未通過

`sanitizer`、`cbmc`、`inductive`、`wp`、`lean` 只在完整性關卡通過後執行，否則為 `SKIPPED`（報告原文：「never executed, model-checked or proved」）；`gates` 不含 `compile` 時同樣如此，因為完整性關卡在編譯關卡通過後才執行。`static_analysis` 照常執行。狀態取自完整性關卡：`FAIL` 得 `STATIC_ANALYSIS_WARNING`，`ERROR` 得 `TOOL_ERROR`，`TIMEOUT` 得 `TIMEOUT`；完整性關卡沒有執行時，狀態為 `UNKNOWN`。修復迴圈中，讓完整性通過的候選算作進展，即使隨後解鎖的關卡找到反例，前提是先前已執行的關卡（`compile`、`static_analysis`）沒有失去通過、也沒有新增失敗

## 程式碼的寫法

### 堆疊框大小

完整性關卡以 `-fstack-usage` 編譯每個可編輯檔案（先以 `-include` 加入一個錨點函式，再加去掉警告控制後的 `compile.flags`，最後是 `-O0 -fno-lto -fembed-bitcode=off`），讀取 clang 寫出的堆疊框大小：超過 1 MiB 的堆疊框為 `STACK_FRAME_TOO_LARGE`，clang 標為 `dynamic` 的堆疊框（執行期才配置的堆疊：VLA、`alloca`、`_alloca`）為 `UNBOUNDED_STACK`。錨點讓 clang 為每個產生程式碼的檔案寫出堆疊用量檔；沒有寫出時（例如 `-emit-llvm`）或編譯的結束碼不是 0，完整性關卡為 `ERROR`。VLA / `alloca` 檢查（`UNBOUNDED_STACK`）以三種方式編譯每個檔案（與前面完全相同的命令不再重複執行，每種方式各自判定同一結果）。

第一次帶上 `compile.flags`，失敗即關閉：只有每一行錯誤都是解析得出的 VLA / `alloca` 診斷時才算通過。第二次把 `compile.flags` 中的系統 include 選項（`-isystem`、`-idirafter`、`-iwithsysroot` 等）改成放在規格 include 目錄之後的 `-I`，保持它們在 `compile.flags` 中的順序，並去掉 `--system-header-prefix=`；`-idirafter` 的目錄因此會先於工具鏈自己的標頭被搜尋，所以這次執行可能在正式建置能編譯的情況下編譯不過。第三次不帶 `compile.flags`，與舊版相同，同樣失敗即關閉，所以只靠某個 `compile.flags` 項才能編譯的檔案會得到 `ERROR`：include 目錄請放在 `sources.include_dirs`，巨集請放在 `compile.defines`。只有第二次執行只增加違規而不會失敗：它編譯不過時，它輸出的 VLA / `alloca` 診斷仍算作違規，其他錯誤行被忽略；但它逾時或編譯器無法執行時仍然算數。因此系統 include 選項、module map 與強制引入標頭中的 pragma，都無法隱藏不帶它們時會被回報的 VLA，而編譯器自己的系統標頭（libstdc++）仍是系統標頭

### 三字元序列

可編輯的 C 程式碼中任何位置（包括註解與字串常值）出現三字元序列（`??/`、`??=` 等）即為 `TRIGRAPH`：clang 在 ISO C 模式（`-std=c17`）下以及 Frama-C（它的 gcc 以 `-std=c11` 執行）會替換三字元序列，CBMC 以 gcc 的 gnu 模式前處理則不會，所以註解結尾的 `??/` 只會對其中一方隱藏下一行。原始字串前綴（`R"`、`u8R"`、`LR"` 等）為 `TOOL_DIVERGENCE`：gcc 的 gnu 模式把它讀成原始字串常值，clang 在 C 中讀成識別字加字串。字串或字元常值帶 `L`、`u`、`U` 或 `u8` 前綴，在含 `cbmc` 或 `wp` 的規格中，出現在可編輯原始碼中，或出現在可編輯單元及其標頭檔行巨集展開之後，皆為 `TOOL_DIVERGENCE`；修復無法改動受保護標頭檔，因此那裡的這類發現會以 `REPAIR_EXHAUSTED` 結束。

`cbmc` 與 `inductive` 關卡還會讀取各自的 `cbmc --preprocess` 文字：其中任何一行上帶前綴的常值，無論 linemarker 或 `#line` 指名哪個檔案（例如在 harness 中用 `L ## s` 拼接出的），皆為 `ERROR`（`TOOL_ERROR`）。原因：CBMC 對這類常值的解碼與 clang 不同（非 ASCII 原始位元組、`u8` 中大於 0x7f 的跳脫序列、`u` 常值中大於 U+FFFF 的字元不拆成代理對、`u'c'` 的型別）。`#elifdef` / `#elifndef`（C23）是 `TOOL_DIVERGENCE`：clang 與 CBMC 的 gcc 會處理它們，Frama-C 的 gcc `-std=c11` 不會。`__FILE__` 也是 `TOOL_DIVERGENCE`，因為 `-fmacro-prefix-map=` 只改變 clang 的值

### 型別選擇與隱藏呼叫

完整性關卡在可編輯程式碼中以及巨集展開之後（因此受保護標頭檔的巨集在可編輯程式碼使用處也會被抓到）拒絕：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type` 為 `TOOL_DIVERGENCE`（CBMC 5.95.1 與 clang 可能選擇不同的關聯：`long x` 時 `_Generic(x, long: 1, long long: 2)` 在 clang 下為 1、在 CBMC 下為 2）；`mode` 屬性為 `TOOL_DIVERGENCE`（CBMC 忽略它：`mode(QI)` 型別在原生建置中為 1 位元組，在 CBMC 中為 4 位元組）；`cleanup` 屬性為 `CONSTRUCTOR`（CBMC 與 Frama-C 都不會呼叫清理函式，所以其中的存取從未被檢查）

### 兩個前端讀法不同的字

適用於含 `cbmc` 或 `wp` 的規格。每一組都用 clang 18 與 CBMC 5.95.1 量測過；在有本規則之前，它們都能得到 `VERIFIED_BOUNDED`，而編譯出的程式有越界存取。clang 丟棄而 CBMC 保留為名稱的字：`_Nonnull`、`_Null_unspecified`、`_Nullable`、`_Nullable_result`、`__pascal`、`__regcall`、`__arm_streaming`、`__arm_streaming_compatible`、`__module_private__`（`long __pascal (slot);` 對 clang 是宣告 `slot`，對 CBMC 是宣告函式 `__pascal`）。型別：`_Float16`（CBMC 把 `+x` 提升為 `float`，並對每次運算捨入）、`_Float32x`、`_Float64x`、`_Float128x`、`__float80`、`__bf16`、`_Decimal32`、`_Decimal64`、`_Decimal128`，帶後綴 `f16`、`f32x`、`f64x`、`w`、`df`、`dd`、`dl` 的常數，`long double`（編譯出的程式用 80 位元 x87，CBMC 用 IEEE binary128：`1.0L + 0x1p-70L == 1.0L` 只在編譯出的程式中成立）連同它的 `L` 常數，`_Complex` 與虛數常數（對齊與乘積不同），以及系統標頭檔用這種型別宣告的名稱和帶這種型別的內建函式（`f32xsqrtf64`、`fabsl`、`strtold`、`conj`、`__builtin_fabsl`）。

`long double` 的 `sizeof`、`_Alignof`、`_Alignas` 與 `max_align_t` 兩邊一致，仍可使用，`DBL_MAX`、`DBL_MIN`、`DBL_EPSILON`、`DBL_TRUE_MIN` 也一樣。型別選擇：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type`，以及 `__auto_type`（`__auto_type s = "abc";` 對 clang 是指標，對 CBMC 是陣列；`<stdatomic.h>` 的原子巨集會用到它）。說明工具能算出什麼的內建函式，在受保護標頭檔與 harness 中尋找（可編輯程式碼由完整性關卡的另一條規則拒絕）：`__builtin_constant_p`、`__builtin_object_size`。CBMC 自己計算其呼叫、因而忽略專案所給函式本體的函式名稱，在受保護標頭檔與 harness 中尋找（可編輯程式碼中的定義由「[外部符號（C）](#外部符號c)」一列的規則拒絕）：`__popcnt`、`__popcnt16`、`__popcnt64`、`__lzcnt`、`__lzcnt16`、`__lzcnt64`。

CBMC 忽略的屬性：`mode`（任何寫法都拒絕，雖然 CBMC 會採用 `mode(__DI__)` 之類的寫法）、`cleanup`、`ext_vector_type`、`address_space`、`matrix_type`、`ms_struct`。`__PRETTY_FUNCTION__`（對 clang 是整個簽章，對 CBMC 只是函式名稱），唯一例外是作為 glibc `__assert_fail` 的最後一個引數，`assert` 會放在那裡。屬性中圓括號不成對的字串或字元常值：CBMC 略過屬性時連引號內的括號也計數，所以 `annotate("))); return 3; ...")` 對 CBMC 是程式碼。陣列指定初始化的範圍：CBMC 把 `[0 ... 7] = 9` 讀成 `[0] = 9`，請逐一寫出元素或以迴圈填入（`case 1 ... 5:` 的範圍兩邊讀法相同，仍可使用）。

在受保護標頭檔與 harness 中（可編輯程式碼由完整性關卡的另一條規則拒絕），讓 clang 以另一種方式計算整個函式的寫法：屬性 `target`、`target_clones`、`cpu_specific`、`cpu_dispatch`（有 FMA 時 clang 對 `a * b + c` 只捨入一次，CBMC 捨入兩次），以及 pragma `clang fp`（`eval_method(double)`）、`clang attribute` 與 `STDC FENV_ROUND`；clang 會展開 `clang fp` pragma 中的巨集，而前處理後的文字看不出來，所以 `contract(off)` 也拒絕：請寫 `#pragma STDC FP_CONTRACT OFF`。運算元除名稱、成員、元素、呼叫、型別轉換、常數與算術之外還含有其他內容的 `typeof`：CBMC 給比較、`!a`、`a && b` 與 `a || b` 的型別是 `_Bool`（建置中是 `int`），不把 `c ? a : b` 與 `a ?: b` 提升為 `int`，並保留 `(x, array)` 中的陣列。因此含有 `__typeof__(a) x = (a);` 的巨集，`MOST(n + 1, p->size)` 可以接受，`MOST(n > 1, k)` 與一個 `MOST` 套在另一個裡則拒絕，其中陣列大小裡的移位（`__typeof__(char (*)[1 << 3])`）也拒絕，因為沒有工具會回報其中位數過大的移位：請先把值放進變數。

字串與字元常值中的跳脫序列：後接數字的八進位跳脫序列（`"\1011"` 在建置中是兩個字元，對 CBMC 是一個；請寫 `"\101" "1"`）、`\8`、`\9`、`\e` 與 `\E`（請寫 `\033`）、帶大括號的跳脫序列（`\x{41}`、`\o{101}`、`\u{e9}`、`\N{...}`），以及 `-funsigned-char` 下大於 127 的字元常數（`'\xff'`；在每個單元的文字中尋找）。在可編輯程式碼中（包括巨集展開之後），每一項都是 `TOOL_DIVERGENCE`（`integrity` 失敗，修復迴圈可以改寫程式碼）。在受保護標頭檔或 harness 中，則在 `cbmc --preprocess` 輸出的文字中尋找：`cbmc` 關卡為 `INCONCLUSIVE`（反例仍會報告；`details.front_end_words` 與 `front-end-word` 診斷給出檔案與行），`wp` 關卡對受保護標頭檔同樣為 `INCONCLUSIVE`，`inductive` 關卡對其 harness 為 `ERROR`。

系統標頭檔的文字不尋找。字串與字元常值會略過，但含有 `??` 或不成對引號的行除外；這種行上的屬性會被報告，因為它的結尾不確定。受保護標頭檔或 harness 中延伸到 `#pragma` 行的屬性也會被報告：CBMC 會計入該行的括號，clang 不會。沒有規則偵測 harness 自己給編譯器內建函式寫的函式本體（`static int __builtin_popcount(unsigned x) { ... }`），CBMC 忽略它：只有原生重放的輸入得到錯誤結果時才會拒絕。偵測不到：既不改變大小也不改變呼叫的屬性

### 預先定義的巨集

僅適用於含 `cbmc` 或 `wp` 的規格。把 clang 在編譯關卡選項（`-std`、`compile.flags`、`compile.defines`）下預先定義的巨集，與 gcc 在各驗證器自身前處理方式下預先定義的巨集比較。CBMC：`-D__CPROVER__ -m64`、`-funsigned-char`、`-std=gnuNN`、它收到的 `-D` 定義，然後是它的 x86-64 定義（`__LP64__`、`__x86_64__` 等），順序與 CBMC 呼叫 gcc 時相同。Frama-C：`-undef -nostdinc` 加 machdep 的內建巨集（`frama-c -print-machdep-builtin-macros`，其中定義了 `unix` 與 `linux`）、`-D__FRAMAC__ -std=c11` 與 `compile.defines`。可編輯程式碼中用到取值不同的巨集即為 `TOOL_DIVERGENCE`。需要 `gcc`，`wp` 還需要 `frama-c`；缺少時完整性關卡為 `ERROR`

## 函式與物件的名稱

### 外部符號（C）

完整性關卡讀取每個可編輯單元的 clang AST（`-ast-dump=json`，使用編譯關卡的選項，去掉 `-save-temps`），以及 harness 和 inductive harness（各以語言標準與 CBMC 的 gnu 模式）、測試驅動程式（語言標準）和每個可編輯單元（CBMC 的 gnu 模式）前處理文字中的系統標頭部分。它還對受保護標頭檔宣告的名稱執行一次 gnu 模式的 clang 探測（`-undef -fno-gnu-keywords -fno-asm`，與 `compile.flags` 無關）。外部定義必須是目標函式，或受保護標頭檔在檔案作用域以外部連結宣告的函式或物件（巨集、`static` 或 `static inline` 輔助函式、結構成員、參數都不算）。它不得是函式庫名稱（目標函式也不例外），否則為 `SYMBOL_OVERRIDE`。

使用函式庫名稱的目標函式有單獨的訊息：受信任的程式碼（harness、CBMC 的函式庫模型、系統標頭的 inline 函式）可能依這個名稱呼叫函式庫函式，這時就會執行可編輯的函式本體，所以修正方法是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名並重新核准（`leanc spec approve`）；只編輯可編輯檔案無法修正。目標函式是 `main`、`nondet_*` 名稱、保留名稱或在 Lean C 的 C 函式庫清單中（例如 `write`）時，以前就已被拒絕，仍然使用原來較短的訊息；修正方法同樣是改名。

可編輯程式碼的 `static` 函式也不得使用這四類名稱，不論定義怎樣書寫（`static unsigned (__popcnt)(unsigned x)`、舊式參數、由巨集拼接的名稱）：CBMC 自己計算對 `__popcnt` 等名稱的呼叫，忽略函式本體。同理，受保護標頭檔不得給編譯器內建函式寫函式本體（`static int __builtin_popcount(unsigned x) { ... }`）：`TOOL_DIVERGENCE`，報告在標頭檔上。一個名稱是函式庫名稱（取第一個符合的理由），如果它在 Lean C 的 C 函式庫清單中、是 ISO C17 函式庫名稱、是 CBMC 5.95.1 有模型的函式或其模型內部定義並呼叫的函式（`pthread_mutex_cleanup`、`pthread_rwlock_cleanup`）、由 harness、inductive harness、測試驅動程式或可編輯單元的系統標頭宣告、是 clang 在該單元中或在 gnu 模式探測中認得的 C 函式庫內建函式，或者（最後）在固定的 glibc 2.39 清單中（glibc 標頭對 clang `-std=gnu17 -D_GNU_SOURCE`、gcc `-std=gnu17 -D_GNU_SOURCE` 或 clang `-std=gnu99 -D_XOPEN_SOURCE=600` 宣告的、或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱，由 `python -m scripts.glibc_names` 重新產生）。

受保護標頭檔宣告的保留名稱（`__x`、`_X`）永遠不是專案 API：可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`，但受保護標頭檔自己的巨集或 `static inline` 輔助函式仍然可以呼叫它（見下文）。匯入必須在允許清單中、由另一個可編輯檔案定義、由受保護標頭檔宣告且既不是函式庫名稱也不是保留名稱，或者只經由受保護標頭檔自己的巨集或 `static inline` 程式碼到達：對函式，標頭文字必須寫出 `name(`；對物件，該名稱不得在可編輯文字中任何地方被宣告。否則為 `DANGEROUS_IMPORT`。

僅因受保護標頭檔把它宣告為專案 API 而被接受的名稱，以及受保護標頭檔自己的巨集或 `static inline` 程式碼呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），在沒有其他可編輯檔案定義它時，還必須由 spec 指定的每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義，即使 `gates` 不含建置該驅動程式的關卡，否則原生程式會從系統函式庫取得它；完整性關卡用 sanitizer 建置的編譯選項加 `-c`（去掉 `-save-temps`）編譯 spec 指定的每個原生驅動程式，並用 `nm` 讀取它的外部定義（弱定義和共用定義也算）；sanitizer 關卡與 Lean 向量連結這個目的檔。否則為 `DANGEROUS_IMPORT`，並有單獨的訊息：它指出宣告該名稱的標頭檔（或說明只有受保護標頭檔的程式碼呼叫該名稱）和缺少定義的驅動程式，首先建議在可編輯檔案中定義它（保留名稱除外），其次是在驅動程式中定義它（保留名稱還要在 harness 中定義）並重新核准；受保護標頭檔只給出原型的函式庫函式有單獨的訊息，它首先建議從受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫它，只有當這個名稱本應是專案函式時才建議改名。

受保護標頭檔宣告了該名稱時，訊息會說明修正需要修改受保護檔案並重新核准（`leanc spec approve`）。clang 執行失敗或輸出無法讀取時為 `ERROR`，逾時為 `TIMEOUT`。可編輯程式碼定義了驗證 harness 也在不同檔案和行定義的函式或物件時，`cbmc` 關卡為 `ERROR`（`TOOL_ERROR`，結束碼 30）

### 函式庫函式（C）

可編輯程式碼可以呼叫 `abs`、`atoi`、`atol`、`atoll`、`bzero`、`calloc`、`div`、`fprintf`、`fputc`、`fputs`、`free`、`labs`、`ldiv`、`llabs`、`lldiv`、`malloc`、`memcmp`、`memcpy`、`memmove`、`memset`、`printf`、`putc`、`putchar`、`putchar_unlocked`、`puts`、`realloc`、`snprintf`、`sprintf`、`strcat`、`strchr`、`strcmp`、`strcpy`、`strlen`、`strncat`、`strncmp`、`strncpy`、`strrchr`、`strtol`、`strtoll`、`strtoul`、`strtoull` 與 `<ctype.h>` 的函式（`isdigit`、`toupper` 等），並使用 `assert`、`errno`、`stdout` 和 `stderr`。`memchr`、`strnlen`、`strstr` 也被接受，但 CBMC 5.95.1 沒有它們的函式本體，呼叫後 `cbmc` 關卡只會是 `INCONCLUSIVE`。其他函式庫函式被拒絕時，訊息會給出可行的做法：只從受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫它；CBMC 沒有模型時（`qsort`、`strtod`）還要在 harness 中定義它。這兩個檔案都要批准，因此該函式本體成為規格的一部分。

`<ctype.h>` 的函式與從字串讀取數字的函式給出 glibc 在 C locale 中的結果（同時呼叫 `setlocale` 或 `uselocale` 的程式會被拒絕，不論 harness 給它們什麼函式本體）。字元必須是 `EOF` 或 `unsigned char` 的值（以負的 `char` 呼叫 `isdigit(c)` 是反例：請寫 `isdigit((unsigned char)c)`），成立的類別是任意正數（巨集 `isdigit` 為 2048），用 `-O1` 以上時 `toupper(c)` 與 `tolower(c)` 要寫成 `(toupper)(c)` 與 `(tolower)(c)`（glibc 的巨集此時使用會被拒絕的 `__builtin_constant_p`），`atoi`、`atol`、`atoll` 讀到的數必須能放進傳回型別，n 個字元的文字需要大於 n 的 `unwind`。

CBMC 的比較函式、`realloc`、`strcat`、`strncat`、`putchar`、`puts`、`fputs`、`printf`、`fprintf`、`tolower`、`toupper`（程式使用 `errno` 時還有 `malloc` 與 `calloc`）模型漏掉 C 函式庫會給的結果，`strcpy` 與 `strncpy` 的模型會拒絕正確的複製；`sizeof` 除了元素個數還乘以別的數或經過型別轉換時，CBMC 5.95.1 給記憶體區塊的大小與程式要求的不同（`malloc((n + 1) * 2 * sizeof(int))` 只有一半；Lean C 會發現並用大小正確的記憶體區塊重跑，所以寫成 `個數 * sizeof(型別)` 較快）；Lean C 以自己的模型回答這些呼叫，所以只能使用比較結果的正負號（以相同字串呼叫兩次可能得到不同的值，建置中也是如此：請比較正負號，不要比較結果），`realloc(p, 0)` 視為已釋放且可能傳回 `NULL`，`puts`、`fputs` 與 `%s` 會讀取整個字串，或讀到精度允許的長度（沒有結尾的字串是反例）。

`strcpy`、`strcat`、`strncpy` 與 `strncat` 可以在同一個結構、表格或堆積記憶體區塊的兩個陣列之間複製（`strcpy(user->full, user->first)`，把表格的各列上移）；複製寫入自己讀取的文字中的位元組（`strncpy` 總是寫入全部 n 個位元組），或 `strncat` 讀取它所延長的文字，才是反例。如果程式有任何文字經由 Lean C 看不到全部陣列的指標複製（把四者之一當作函式指標、由結構、一列或單一成員得到的字元指標、保存在記憶體中的成員陣列指標、疊放在另一個陣列上的結構、假設中的複製），同一物件內的複製就是 `UNKNOWN`：請寫出陣列本身，或經由緩衝區複製。

`snprintf` 與 `sprintf` 對 `%d`、`%i`、`%u`、`%x`、`%X`、`%o`、`%c`、`%s` 及其旗標、寬度、精度和長度寫出與 C 函式庫完全相同的文字，對 `%p` 寫出長度可能的任意文字。文字超出緩衝區或覆蓋自己的字串引數，都是反例。離開呼叫所寫的成員或矩陣的一列（`r->name`、`table[i]`、`table + i`、`r->name + n`、`n > 3 ? r->name : r->code` 的兩個分支）也是反例，`puts`、`fputs`、`%s`、`atoi` 或 `strtol` 讀取時也一樣：文字的結尾，或精度允許的全部字元，必須位於該陣列之內，而且 `table` 必須有第 `i` 列。

結構末尾長度為 0 或 1 的陣列，只有經由指向該結構的指標（`p->data`）時才可以更長；在變數或 union 中（`u.item.data`），文字與索引都以宣告的長度為準：請宣告為 `char data[]`。看不出這種引數中的指標指向什麼時（`__typeof__`、`float *`、有兩種意義的 `typedef` 名稱），該呼叫被拒絕（`TOOL_ERROR`）：請把陣列轉換為 `char *`。經由區域指標變數、參數或函式傳回值到達時，Lean C 也檢查該陣列；經由存在記憶體中的指標到達時，依「[CBMC 漏掉的檢查](gate-cbmc.zh-Hant.md#cbmc-漏掉的檢查)」一列所述檢查，例外列在[限制一節](limitations.zh-Hant.md)；`verification.unwind` 必須大於最長的字串。

`memcpy`、`memmove`、`memset` 與 `bzero` 也由自己的模型回答：大小不是常數的呼叫之後，CBMC 的模型會讓最後一個元素保持原值。這樣的呼叫若寫入超過約 1000 位元組、元素長於一個位元組的陣列，或寫到任何超過幾百位元組的物件中不是常數的位置，仍可能需要數 GB 記憶體：請以較小的大小常數驗證。`snprintf` 或 `sprintf` 寫入大小不是常數的堆積記憶體區塊時也是（`n = snprintf(NULL, 0, ...); p = malloc(n + 1);`：一個短字串加三個數字就用掉 4 GB 以上）：請讓區塊容得下最長的文字，例如 `malloc(48)`。

寫入會增長的緩衝區（`realloc`，或新記憶體區塊加複製）時，如果程式還在某個條件之下建立堆積上的記錄，或建立超過 8 個，也可能如此：請不帶條件地建立它們，或改用變數。下列情形 `cbmc` 關卡保持 `INCONCLUSIVE` 並指出位置：四個 `printf` 函式的格式不是字串常值、含 `%n`，或引數型別與轉換讀取的不同（以 `%d` 輸出 `long`：請先轉型）；`snprintf` 或 `sprintf` 使用其他轉換（`%f`）；在 `inductive` 關卡中還有所有 `snprintf` 與 `sprintf`，以及引數不是字串常值的 `%s`（其他字串用 `fputs` 輸出）；`memcmp` 比較含填充位元組的記錄（改為比較成員）或經由指標呼叫；harness 使用 CBMC 內建的 `__CPROVER_array_copy`、`__CPROVER_array_replace`、`__CPROVER_array_set`（inductive harness 還有 `__CPROVER_havoc_slice`），它們會同樣漏掉位元組（改用 `memcpy`、迴圈或 `__CPROVER_havoc_object`）；呼叫 CBMC 模型未經量測為完整的函式庫函式（`sqrt`、`pow`、`strerror`、`setlocale` 等；請在 harness 中給它函式本體；`__builtin_abs` 請改用 `abs`）。

harness 呼叫 `__CPROVER_allocate` 為 `TOOL_ERROR`，因為這種記憶體區塊的大小也可能與要求的不同：請呼叫 `malloc` 或 `calloc`。程式碼自行宣告函式庫函式而不引入標頭檔時，若在函式庫用整數之處寫成 `float`（或相反），會被拒絕。`_GNU_SOURCE` 之類的特性測試巨集要放在 `compile.defines`，不要寫在原始碼中。`T a[n][k]` 這樣的參數是 `UNBOUNDED_STACK`，CBMC 5.95.1 也會因此中止：請傳入一維指標和各個大小

### 驅動程式的定義（C，Linux）

測試與 Lean 測試向量必須執行已批准驅動程式自己的函式與物件。可編輯程式碼定義了原生驅動程式以弱符號或 common 符號定義的名稱時，完整性關卡回報 `SYMBOL_OVERRIDE`，因為連結器會採用可編輯程式碼的定義；驅動程式中目標函式的弱替身也算。可編輯程式碼中的弱定義或 common 定義（屬性 `common`，或使用 `-fcommon` 而沒有初始值）也是 `SYMBOL_OVERRIDE`：連結器可能採用驅動程式的定義。之後驅動程式的目的檔在連結時輸出 GNU ld 的連結對映，只有當驅動程式定義的每個外部名稱在程式中都位於它自己的區段與位移處，而且沒有連結器腳本參與時，`sanitizer` 關卡與 Lean 向量才會通過：`compile.flags` 中沒有 `-T` 選項，也沒有內容多於 `INPUT` 與 `GROUP` 的文字檔函式庫。

連結器腳本可以改綁、清空或丟棄驅動程式或 sanitizer 執行期的定義，而連結對映不會全部顯示。其他情形為 `ERROR`（`TOOL_ERROR`）；測試失敗仍照常回報。結果在 `details["driver_bindings"]`；其中 `replaced` 是被 sanitizer 執行期或連結器自己取代的驅動程式定義（弱定義的 `xdr_int`、`_end`）：沒有測試因此失敗時關卡仍會通過。C++ 與 Linux 以外的系統顯示 `not checked`。Lean C 只讀取 GNU ld 的連結對映，所以由其他連結器連結的程式（`-fuse-ld=lld`，或 clang 自身預設使用其他連結器）在測試通過時結果為 `ERROR`。

會被拒絕的誠實專案：驅動程式帶有本就要由可編輯程式碼取代的弱預設定義、標頭檔以 `-fcommon` 共用暫定定義的物件、選擇其他連結器的 spec，以及任何連結器腳本，包括只安排區段或只定義常數的腳本

### 物件或函式的第二個名稱

適用於含 `cbmc`、`inductive` 或 `wp` 的規格。受保護標頭檔中的 `extern int g_b __asm__("g_a");` 使 `g_b` 與 `g_a` 對編譯器而言是同一個物件。Frama-C 保留兩個變數，所以 `g_a = 1; g_b = 5; return g_a;` 曾被 `PROVED` 為傳回 1；CBMC 會遵循一般的標籤與 `alias` 屬性，但不遵循函式內的標籤、以 `\01` 開頭的標籤、`#pragma redefine_extname` 或函式之外的組合語言，這些曾得到 `VERIFIED_BOUNDED` 或 `VERIFIED_INDUCTIVE`。該關卡讀取可編輯原始檔的 clang 語法樹（CBMC 關卡還讀取自己的 harness），對專案檔案中每個代表其他符號而非自身名稱的宣告以 `UNKNOWN` 結束，並指出檔案、行號與名稱：asm 標籤（包括全域暫存器變數，也包括寫在 `sizeof` 或陣列長度裡、作用到後面宣告的標籤）、`alias`、`weakref`、`ifunc` 與 `internal_linkage`（每個檔案各有一個物件）屬性、`#pragma redefine_extname` 與 `#pragma weak b = a`（也包括用於系統標頭檔的函式）、函式之外的任何組合語言、glibc 為自己的變數取的第二個名稱（`__timezone`、`__environ`）、這些檔案只宣告而由連結器定義的名稱（`__start_<section>`、`__stop_<section>`、`__bss_start`、`end`），以及這些檔案沒有定義其名稱的 weak 宣告（編譯出的程式中它的位址為 0，驗證器從不這樣認為；其他檔案中的 `static` 或 `inline` 定義不算）。

CBMC 關卡還會拒絕只在部分宣告中帶有 `section` 屬性的物件或函式，因為 CBMC 會把它當作兩個物件。各關卡都拒絕呼叫方式屬性（`ms_abi`、`vectorcall`、`preserve_most`、`pass_object_size` 等）只寫在部分宣告中的函式、函式指標或成員：編譯出的程式此時用函式不會讀取的暫存器傳遞引數，而驗證器都看不到；請處處引入同一個標頭檔。系統標頭檔內部的標籤（`scanf`、`strerror_r`、`lseek64`）、重複自身名稱的標籤，以及區域變數的 `register int x __asm__("ebx")` 可以接受。請讓每個物件和函式只有一個名稱；函式需要另一個名稱時，寫一個呼叫它的 `static inline` 函式

## 檔案與編譯器選項

### 快照時間

Lean C 把原始碼複製到執行的 `snapshot/`，並給其中每個檔案各自不同的整秒修改時間。gcc（`cbmc --preprocess`、`goto-cc`、Frama-C）在之前開啟過的某個檔案大小相同、位元組相同（忽略開頭的 UTF-8 BOM）、秒數相同且已被標為 `#pragma once` 或被 `#import` 時，會略過該檔案；clang 則會進入。兩個副本若在同一秒寫入，第二個位元組相同的 `#pragma once` 標頭檔就只會對 CBMC 消失。在含 `cbmc` 或 `wp` 的規格中，integrity 會再次檢查這些時間：兩個快照檔案落在同一秒即為 `ERROR`（`TOOL_ERROR`）。

每個列出的名稱都單獨複製，所以在專案中是同一檔案硬連結的兩個列出檔案，在任何規格中都是 integrity `ERROR`：透過這兩個名稱引入的 `#pragma once` 標頭檔，專案建置只進入一次，快照建置則進入兩次

### 只讀已批准檔案

只有當關卡所執行的已批准程式在沒有可編輯檔時仍然相同，關卡才會通過。每次執行都有一個只含受保護檔的 `approved/` 目錄。在 `cbmc` 與 `inductive` 關卡中，`cbmc --preprocess` 從該目錄再讀一次 harness，輸出的文字必須相同。在 `sanitizer` 關卡與 Lean 測試向量中，clang 在該目錄中以同一命令再編譯一次驅動程式，寫出的目的檔位元組必須相同；這涵蓋 `#include`、`__has_include`、引入搜尋順序、`.include` 與 `.incbin`（使用 `__TIME__` 的驅動程式以固定時鐘比較）。harness 或驅動程式進入可編輯檔，或以經過 `/proc` 或 `/dev` 的路徑進入任何檔案，都會被指名拒絕。harness 使用這樣的路徑時更早被拒絕：integrity 把該檔案宣告的每個名稱當作函式庫名稱（可編輯程式碼定義了其中之一時為 `STATIC_ANALYSIS_WARNING`，被引入的原始檔就是如此），而且必須能在沒有專案自己的標頭檔時讀懂該檔案（否則為 `TOOL_ERROR`）；兩者都通過的檔案則停在 `cbmc` 關卡的文字比對（見下文「[程式文字](gate-cbmc.zh-Hant.md#程式文字cbmc)」，`UNKNOWN`）。

出現差異為 `ERROR`（`TOOL_ERROR`），超過時限為 `TIMEOUT`；測試失敗、反例或尚未完成的證明仍照常回報，差異則以診斷（規則 `editable-dependence`）列在旁邊，除非關卡在這項比對之前就已停止（例如契約檔被拒絕）。編輯可編輯檔無法消除它，因此 `run` 與 `repair` 此時不呼叫 provider（見 [`compile.flags` 一列](#compileflags)）。有些誠實的專案會被拒絕：`#include` 可編輯原始檔的 harness 或驅動程式（unity 或白箱建置），以及文字取決於某個可編輯檔是否存在的已批准檔案；若要呼叫可編輯檔的函式，請在受保護標頭檔中宣告它，並去掉可編輯檔中的 `static`；已批准檔案所需的巨集、型別與表格請放進受保護標頭檔；詢問可編輯檔是否存在的 `__has_include` 請刪除。沒有 bwrap 時，內嵌組合語言中指向專案或執行目錄的路徑不會被發現

### `compile.flags`

每一項都是一個選項，值直接接在選項後面（`-Iinclude`、`-DNAME=1`、`-std=c17`、`-includepre.h`）。規格驗證拒絕輸入檔、`-` 與 `--`。完整性關卡會詢問 clang（`clang -### <項>`）某一項是否把下一項當作自己的值（`-I -Wno-such-dir`、`-iprefix -funsigned-char`）；這樣的項得 `TOOL_ERROR`，因為 CBMC 轉換與堆疊檢查把每一項都當作獨立選項讀取。另外拒絕：`-fsanitize*` / `-fno-sanitize*`（sanitizer 由 `tests.sanitizers` 決定），以及把參數交給內部工具或替換工具鏈的選項：`-X...`（`-Xclang`、`-Xanalyzer`、`-Xlinker` 等）、`--for-linker`、`-mllvm`、`-Wp,` / `-Wa,` / `-Wl,`、`--analyze...`、`@file`、`--config`、`-fplugin` / `-fpass-plugin`、`-ccc-*`、`-B` / `--prefix`、`--ld-path` / `-fuse-ld=<path>`、`-resource-dir` / `--resource-dir`、`--sysroot` / `-isysroot`、`-ivfsoverlay` / `-vfsoverlay`、`--gcc-toolchain` / `--gcc-install-dir`、`-nostdlib` / `--no-standard-libraries` / `-nodefaultlibs` / `-nostartfiles`、`--driver-mode`。

改變前處理器輸出或在產生程式碼之前就停止的選項也會被拒絕，因為完整性關卡以 `compile.flags` 讀取前處理後的原始碼：`-E`、`-P` / `--no-line-commands`、`-C` / `-CC`、`-d*`（`-dM`、`-dD` 等）、`-M` / `-MM`、`-fdirectives-only`、`-frewrite-includes`、`-fuse-line-directives`、`-fkeep-system-includes`、`-fminimize-whitespace`、`-traditional-cpp`、`-fsyntax-only`、`-fdriver-only`；前處理輸出中沒有該檔案的 linemarker 時為 `ERROR`。改變 C 原始碼斷詞方式的選項也會被拒絕，因為 CBMC 以 gcc 的 gnu 模式（最高 gnu11）前處理，Frama-C 以 gcc 的 `-std=c11` 前處理：strict C89/C90（`-std=c89`、`-std=c90`、`-std=iso9899:1990`、`-std=iso9899:199409`、`-ansi`，它們沒有 `//` 註解）、C23（`-std=c23`、`-std=c2x`、`-std=gnu23`、`-std=gnu2x`，它們有數字分隔符），以及 `-fdigraphs` / `-fno-digraphs`。

`-Wwrite-strings` 會被拒絕：clang 把它轉成 `-fconst-strings`，讓字串常值的型別變成 `const char[N]`，而沒有任何驗證器套用這一點。靜態分析收到其餘參數。CBMC 會收到 `-D`、`-I`、`-std=` / `--std=` 與 `-funsigned-char`（有號 `char` 是 CBMC 在 x86 上的預設），GCC 的長拼法（`--define-macro=`、`--undefine-macro=`、`--include-directory=`、`--unsigned-char`、`--signed-char`）也一樣，但絕不會收到 `NDEBUG`。CBMC 從不收到 `-U`：排在同名 `-D`（函式型巨集也一樣）之後的 `-U` 會去掉那個 `-D`，而每個 `-U` 都會被列為未套用。

警告與 `-g` 參數沒有語意影響，但 `-Wdeprecated` / `-Wno-deprecated` 除外：它們在 C++ 中決定 `__DEPRECATED`，因此會保留給堆疊檢查。其餘參數列在假設「compile.flags not applied by CBMC」中，而且只有證明它們不改變 CBMC 所檢查的程式時，`cbmc` 關卡才會通過。至多改變預先定義巨集的選項（`-O2`、`-fPIC`、強化、連結）：有無這些選項時 `clang -E` 輸出的專案程式碼行必須相同，並且在有最佳化層級時專案程式碼行不得含有允許最佳化器改變浮點運算的 pragma（`float_control`，以及任何形式的 `clang loop`：`vectorize(enable)` 會以別的順序把各數相加）。

影響會出現在 clang 未最佳化 LLVM IR 中的選項（`-march=`、`-mavx2`、`-ffreestanding`、`-fshort-enums`、`-mlong-double-64`、`-fmacro-prefix-map=`、`-isystem`、`-U` 等）：有無這些選項時每個可編輯單元的 IR 必須相同（若 CBMC 讀到的文字只在程式碼上與 clang 的一致，則比較該文字的 IR）；它們啟用 FMA 指令時，IR 中也不得有 clang 可以融合的乘加（`-ffp-contract=off`）。其他選項（`-ffast-math`、`-Ofast`、`-ffp-contract=fast`、`-fshort-wchar`、`-fcommon`、`-L`、`-T`、Lean C 不認識的選項）一律拒絕。被拒絕的選項使原本通過的 `cbmc` 關卡改為 `INCONCLUSIVE`（`UNKNOWN`），並在摘要中指明；反例仍會回報。

最後一類與強制引入只看規格就能判定：`spec approve` 與 `spec review` 會警告，`inductive` 關卡在建置前停止，`run` 與 `repair` 不呼叫任何 provider。其他類別中，如果第一次驗證已經拒絕某個選項，`run` 與 `repair` 也不會為修復呼叫 provider：除非修復後的程式碼不再依賴該選項，否則同樣無法通過驗證。harness（連同它引入的標頭檔）中有兩個工具讀法不同的字、文字、列舉或位元欄位運算元、初始值或大小常數，或有會指定的條件時，有契約的迴圈呼叫了 inductive harness 中含有迴圈的函式時，以及「[只讀已批准檔案](#只讀已批准檔案)」與「[驅動程式的定義](#驅動程式的定義clinux)」兩列的問題仍在時，也不呼叫 provider，因為任何候選都改不了它們；各關卡把這些問題一併列在 `details.approved_file_problems`。如果這類問題要到後面的某次驗證才顯現（大小常數在通過之前最後才比較），修復輪次就此結束，訊息會指明原因。

只在可編輯原始檔中出現的差異（例如它呼叫了受保護標頭檔中的某個輔助函式）不會結束修復：別的候選可以不用它。強制引入（`-include`、`--include=`、`-include-pch`、`-imacros`、`--imacros`，列在 `details.compile_flags.forced_includes`）插入的文字由 clang 編譯而 CBMC 從未看到，因此同樣使原本通過的 `cbmc` 或 `inductive` 關卡改為 `INCONCLUSIVE`。對 WP 而言，每一項要麼被套用，要麼沒有語意影響（警告與 `-g` 參數，同上），要麼未被套用。只有當建置的 `char` 有號性與 Frama-C machdep 的相同（`x86_64` 上為有號）時，char 有號性才算被套用。

建置的有號性取最後一個 char 有號性參數（`-fsigned-char`、`-fno-unsigned-char`、`--signed-char` 為有號），否則取 `clang <compile.flags> -dumpmachine` 輸出的建置目標的預設值：架構 `x86_64`、`i386`、`x32`（CBMC 使用的同一張表）為有號，其他架構視為未知是否有號。沒有 char 參數時，未知是否有號的目標（如 `aarch64-unknown-linux-gnu`）會加入未套用項 `(default char of build target ...)`；查詢失敗或無法解析的三元組無論參數如何都會加入 `(build target unknown: ...)`。最後一個 `-std=` / `--std=` 選擇 C11 或 C17（`c11`、`c1x`、`iso9899:2011`、`c17`、`c18`、`iso9899:2017`、`iso9899:2018`）時該參數被套用；它與 `language.standard` 一樣以「Frama-C preprocesses and parses the code as c11」揭露。

`gnu*` 與其他標準不被套用。其餘各項都未被套用，包括 `-D`、`-U` 與 `-I`（Frama-C 只收到 `sources.include_dirs` 與 `compile.defines`）。未被套用的項列在「compile.flags not applied by Frama-C」中（`wp` 階段的 `details.compile_flags`）。只要有其中任何一項，證明就是 `wp` 關卡的 `INCONCLUSIVE`（`UNKNOWN`），絕不是 `PROVED`，而 Frama-C 模型下的結果保留在 `details.frama_c_model_verdict` 中。此時不會嘗試證明修復
