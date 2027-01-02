# `cbmc` 關卡：CBMC 讀法不同的 C 程式碼

[README](../README.zh-Hant.md) · [English](gate-cbmc-c-code.md) · [简体中文](gate-cbmc-c-code.zh-Hans.md) · **繁體中文**

CBMC 5.95.1 對某些 C 程式碼的計算與編譯器不同，因此錯誤的程式可能通過，正確的程式可能失敗。本頁列出 Lean C 已知的情形：如何測得、關卡如何處理，以及怎樣寫才能讓兩邊一致。請直接閱讀關卡訊息所指的那一節；該關卡的其餘部分見[執行、harness 與重放](gate-cbmc.zh-Hant.md)。

這些規則堵住了「關卡通過、但程式碼其實沒被真正檢查」的漏洞；仍未堵住的列在[限制](limitations.zh-Hant.md)中。它們都不會把失敗變成成功。

每一節原本是同一張表格中的一列，所以文中把各節稱為「列」；連結指出所指的是哪一節。

目錄：

- [字詞、佈局與大小](#字詞佈局與大小)
  - [CBMC 丟棄的字（CBMC）](#cbmc-丟棄的字cbmc)
  - [記錄佈局（CBMC）](#記錄佈局cbmc)
  - [大小常數（CBMC）](#大小常數cbmc)
- [型別與轉換](#型別與轉換)
  - [列舉、位元欄位、union（CBMC）](#列舉位元欄位unioncbmc)
  - [溢位檢查、浮點轉換、舊式呼叫、位址（CBMC）](#溢位檢查浮點轉換舊式呼叫位址cbmc)
- [陣列、物件與指標](#陣列物件與指標)
  - [長度未知的陣列、初始值（CBMC）](#長度未知的陣列初始值cbmc)
  - [跳過宣告的跳躍、指向多個物件的指標（CBMC）](#跳過宣告的跳躍指向多個物件的指標cbmc)
  - [整個陣列與原子內建函式（CBMC）](#整個陣列與原子內建函式cbmc)
  - [空指標檢查之後的指標（CBMC）](#空指標檢查之後的指標cbmc)
  - [商、已結束的變數、字串常值、成員陣列、分離的名稱（CBMC）](#商已結束的變數字串常值成員陣列分離的名稱cbmc)
- [值、呼叫與順序](#值呼叫與順序)
  - [CBMC 編造的值、C 中並不存在的溢位（CBMC）](#cbmc-編造的值c-中並不存在的溢位cbmc)
  - [函式表的呼叫、參數、重複的存取、遞迴（CBMC）](#函式表的呼叫參數重複的存取遞迴cbmc)
  - [求值順序（CBMC）](#求值順序cbmc)

## 字詞、佈局與大小

### CBMC 丟棄的字（CBMC）

CBMC 5.95.1 把 `__aligned`、`__aligned__`、`__cdecl__`、`__clrcall`、`__w64`、`_cdecl`、`_fastcall`、`_stdcall` 當作它會忽略的關鍵字，把 `__CPROVER_thread_local` 當作儲存類別關鍵字，而且不給任何訊息；clang 18 則把它們都編譯成普通名稱。對那八個被忽略的字實測：以這些字命名的結構欄位不會出現在 CBMC 分析的結構裡（`sizeof` 和其後的位移就與編譯出的程式不同），參數會失去名稱，沒有初始值的變數會消失，以這些字命名的 struct、union 或 enum 標籤會連同用它宣告的變數一起消失，以這些字命名的最後一個列舉常數會消失，`a + __w64 + b` 被讀成 `a + (+b)`。

`typedef size_t __CPROVER_thread_local;` 會讓每個使用該 typedef 的宣告變成 `int`。其他量測過的用法是 CBMC 剖析錯誤（有初始值的變數、函式名稱、標號、帶值的列舉常數、名為 `__CPROVER_thread_local` 的欄位）。在 CBMC 分析任何東西之前，`cbmc` 關卡在 `cbmc --preprocess` 為每個單元（每個可編輯原始檔和 harness，連同它們含入的所有標頭檔，也包括 vacuity 文字）輸出的文字中，按完整識別字尋找這些字。命中即為 `cbmc-silent-word` 診斷，`cbmc` 為 `ERROR`（`TOOL_ERROR`）。尋找讀的是字元而不是 C 語彙單元，所以拼出這些字的字串常值、`#pragma` 行或檔名也會被拒絕：按 C 詞法略過常值的尋找，會漏掉 `__attribute__((note('??/'')))` 之後被丟棄的欄位，而 clang 和 CBMC 都把那段文字讀作程式碼（實測）。

唯一的例外是作為屬性名稱的 `__aligned__`：緊接在 `__attribute__((` 或 `__attribute((` 的 `((` 之後，或在該清單中的逗號之後，並且它在清單中之前只有名稱、數字、逗號、圓括號、`*`、`+`、`-` 和空白，往回最多 256 個字元，而且該 `__attribute__` 所在行在它之前沒有 `#`（往回最多 4096 個字元）；系統標頭檔會這樣用。這裡的空白指空格、tab 或換行（在換頁、垂直定位或歸位字元之後，該名稱會被報告）；`__attribute__` 與它的兩個圓括號之間可以有空白，只要 `__attribute__` 的起點在清單之前最多 64 個字元。`#` 這個條件來自實測：`#pragma` 行可以以 `__attribute__((` 結尾，下一行名為 `__aligned__` 的欄位 clang 會保留，CBMC 會丟棄。

`__cdecl`、`__fastcall`、`__stdcall`、`__thiscall`、`__vectorcall` 不在清單中：clang 18 和 CBMC 一樣會丟棄它們。清單已對照 CBMC C 掃描器的 281 個識別字形關鍵字（取自 CBMC 6.6.0 的原始碼；手邊沒有 5.95.1 的原始碼），每個字分別作為變數、參數、欄位和 typedef 名稱量測：除清單外，clang 保留為名稱而 CBMC 不給訊息就改掉的字只有嚴格 `-std` 下的 `asm`；gcc 會拒絕那段文字，`cbmc` 關卡隨之為 `INCONCLUSIVE`（對 harness 和受保護標頭檔中的 typedef 實測）。已知限制，本規則偵測不到（在可編輯原始檔及其標頭檔中，這些對齊差異由[下面的記錄佈局比較](#記錄佈局cbmc)拒絕；在 harness 中只比較程式文字寫出的大小）：CBMC 忽略不帶參數的對齊屬性（`__attribute__((__aligned__))` 或 `((aligned))`：clang 對齊到 16，CBMC 不對齊），它對其他對齊要求的讀法也與 clang 不同；實測：結構成員上參數是運算式而不是數字時會被忽略（`__aligned__(4 * 2)` 或 `aligned(4 * 2)`：clang 的 `sizeof` 是 16，CBMC 是 2），用作成員的 typedef 上的這種屬性和 `_Alignas(long)` 也一樣，而同一成員上有兩個對齊屬性時，CBMC 取最後一個，clang 取較大的；以及讓 clang 與 CBMC 讀到不同文字的已核准檔案（受保護標頭檔或 harness；本規則看不到，由程式文字比較拒絕），在受保護標頭檔中實測了兩種做法。

三字元組：clang 的 ISO 模式會替換它們，CBMC 使用的 gcc 前置處理不會，所以在 `//??/` 之後兩者對哪些文字是程式碼看法不同；前置處理文字裡可以是一個真正的 `__aligned__` 屬性，而 clang 編譯的是同名欄位，同樣的分歧不用清單中的任何字也能造成假成功。`#pragma` 行裡的巨集：寫在 `#pragma redefine_extname a b` 之後的巨集，gcc 的前置處理會把它的展開結果當成程式碼印出，而 clang 和 gcc 作為編譯器都忽略這些多餘的語彙單元；只存在於那段輸出文字中的欄位不用清單中的任何字就是假成功，而這樣印在 `((__aligned__))` 之前的 `__attribute__`，會讓 clang 的同名欄位在本規則讀的文字裡變成真正的屬性（本規則不報告）。用 `__aligned__` 量測的兩種寫法關卡都不會通過：gcc 拒絕宣告中間的 pragma（`INCONCLUSIVE`），或 CBMC 無法剖析那段輸出文字；目前不知道任何用清單中的字而能通過的寫法

### 記錄佈局（CBMC）

CBMC 5.95.1 對某些 struct 和 union 的佈局與 clang 不同。已測得的例子：`struct { unsigned short kind; union { char name[14]; unsigned int speed; } body; }`（CBMC 為 32 位元組，clang 為 20 位元組）、`unsigned int` 之前的一串 `unsigned char` 位元欄位（8 與 12 位元組）、不帶參數的對齊屬性和 `_Alignas(型別)`（CBMC 不套用）、在空堆疊上的 `#pragma pack(pop)`（clang 保留緊縮設定，CBMC 取消），以及 `compile.flags` 中 CBMC 不套用的佈局選項（`-fpack-struct`、`-fshort-enums`、`-mms-bitfields`）。依賴這類型別的 `sizeof`、`offsetof` 或 `_Alignof` 的程式碼，會依編譯後的程式所沒有的佈局被檢查。

verify 執行之後，關卡對每個可編輯原始檔用 clang 編譯該單元（compile 關卡的選項，再加 `-g -gdwarf-5 -gno-split-dwarf -fno-debug-types-section -fstandalone-debug -fno-eliminate-unused-debug-types -fno-lto -fembed-bitcode=off`），並用 `llvm-dwarfdump --debug-info` 從目的檔的除錯資訊讀出每個 struct 和 union；同時從前處理單元的 `cbmc --show-symbol-table` 讀出同樣的記錄。在專案檔案中宣告的每個記錄都必須被兩個工具列出，且種類（struct 或 union）、成員名稱、大小、成員位移、成員大小、陣列元素大小和位元欄位位置相同。兩個工具對某個標籤各只列出一個記錄時，這兩個記錄只按標籤配對，不論宣告在哪裡。

一個單元內同一標籤有多個記錄時（區塊作用域），每個記錄按其定義所在的行配對；若該行上同標籤的記錄不止它一個，它就必須與 CBMC 中該標籤的每個記錄一致。無名記錄按其定義所在的行配對：該行上兩個工具各只有一個無名記錄時，與該行的 CBMC 記錄比較；否則，該行上兩個工具各只有一個與它同種類、同成員名稱的無名記錄時，與那個 CBMC 記錄比較。CBMC 把成員相同的無名記錄合併為一個記錄，位置取第一個的宣告處，因此所在的行無法決定比較對象的無名記錄，會與兩個工具都列出的 typedef 名稱所指的記錄比較；沒有這種名稱時，若它是另一個記錄的按值成員，則視為已比較（那個記錄的比較涵蓋它的成員）；否則它必須與 CBMC 中同種類、同成員名稱的每個無名記錄一致。這種配對只有在除錯資訊列出單元定義的每個記錄時才可靠，而實際並非如此：clang 不為定義在運算式內（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、轉型、複合字面值）、參數列內，或它不產生程式碼的函式（單元從未呼叫的 `static` 或 `inline` 函式）內的記錄寫除錯條目；記錄位於運算式或轉型內、或位於只在死碼中被呼叫（`if (0) helper();`）的 `static` 函式內時，CBMC 會列出它，於是同標籤的另一個記錄、或同一行上成員名稱相同的另一個記錄，會被拿來代替它比較。

因此關卡用 clang 再編譯該單元一次，選項相同、另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`，印出 clang 完成定義的每個記錄，並要求該清單與第一次編譯的除錯資訊一對一列出相同的記錄。清單出自獨立的一次編譯，是因為這兩個選項會改變 clang 編譯出的佈局：帶上它們，clang 在右大括號處就為記錄佈局，寫在大括號之後的屬性尚未套用（已測得：`struct { char c; int i; } __attribute__((packed))` 不帶這兩個選項為 5 位元組，帶上為 8 位元組），所以清單只讀名稱、種類與行號，不讀大小。

對齊用探針結構（`struct { char lead; T member; }`）比較：在 `#pragma pack()` 之後把它們附加到兩個工具的前處理文字末尾；專案檔案在檔案作用域宣告的每個 struct、union、enum 標籤和每個完整物件型別的 typedef 各有一個，名稱出現在專案文字中的每個系統 struct 或 union 也各有一個。兩個工具都列出的系統記錄同樣比較；只有一個工具列出的系統記錄則忽略（clang 與 CBMC 讀取的編譯器自帶標頭檔不同：`<stdatomic.h>` 只對 clang 宣告 `struct atomic_flag`）。系統型別只有在專案文字寫出其名稱時才有對齊探針：`<pthread.h>` 的 `__pthread_unwind_buf_t` 在 clang 中對齊為 16、在 CBMC 中為 8，因此寫出該名稱的程式為 `ERROR`，只包含 `<pthread.h>` 的程式則不是。

每個差異都是一條 `record-layout` 診斷。這個步驟只會拿掉「通過」：關卡原本會通過時改為 `ERROR`（`TOOL_ERROR`），摘要即佈局問題。同一次執行中 CBMC 找到的反例照常回報（`COUNTEREXAMPLE_FOUND`），因其他原因為 `INCONCLUSIVE` 的執行仍為 `INCONCLUSIVE`；此時佈局問題記在 `details["record_layout_problem"]`、一條備註以及（有差異時）診斷中。佈局有差異時，CBMC 是按它自己的佈局算出該反例的，編譯出的程式中未必會發生，與沒有本步驟時相同。同樣以 `ERROR` 取代通過：

- clang 的記錄佈局清單與其除錯資訊列出的記錄不相同的單元（定義在運算式內的 struct 或 union：`sizeof(struct { int a; char b; })`、`offsetof(struct { char c; long d; }, d)`、`&(struct { int x; int y; }){1, 2}`，或編譯期斷言巨集的 `sizeof(struct { int : -!!(e); })`；
  - 定義在參數列內的；
  - 定義在單元從未呼叫的 `static` 或 `inline` 函式內的，例如函式本體含有 `union { float f; unsigned u; } pun;` 而未被使用的 `static inline` 輔助函式；
  - 系統標頭檔也算：clang 的 intrinsics 標頭檔在 `static inline` 輔助函式內定義 `struct __loadu_pd` 這類記錄，因此包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的單元無法通過（已測得：呼叫 `_mm_add_epi32` 的單元沒有本步驟時通過關卡，有本步驟時為 `ERROR`），而包含 `<immintrin.h>` 的單元雖有同樣的記錄，有無本步驟都是 `INCONCLUSIVE`，因為 CBMC 把該標頭檔的輔助函式所呼叫的 `__builtin_ia32_*` 函式回報為未宣告；
  - 測過的 35 個 C 與 POSIX 標頭檔沒有這種記錄；
  - clang 的清單不說明某個記錄為何沒有除錯條目，所以關卡無法把這些誠實的情況與 CBMC 會列出的情況分開；
  - 對別處定義的記錄使用複合字面值或轉型不受影響；
  - 還有 `-fblocks` 下的區塊指標型別，clang 會為它列出自己產生的描述記錄；這種程式原本就是 `INCONCLUSIVE`（關卡為檢查隱式 `int` 而執行的 `gcc -fsyntax-only` 不接受區塊語法，給出 `implicit-int-unchecked` 診斷），現在仍是 `INCONCLUSIVE`）、
- 列出記錄的那次編譯失敗而一般編譯成功的單元（常數運算式依賴寫在右大括號之後的屬性：`struct wire { char kind; int length; } __attribute__((packed)); _Static_assert(sizeof(struct wire) == 5, "");` 在列出記錄的編譯中失敗，因為該記錄在那裡是 8 位元組；把屬性寫在標籤之前（`struct __attribute__((packed)) wire { ... }`）或使用 `#pragma pack` 則沒有這個影響）、
- 前處理後的文字寫出 `__va_list_tag` 或 `__NSConstantString_tag` 的單元（這是 clang 自己宣告的兩個記錄的標籤；清單無法分辨程式以這種標籤定義的記錄與 clang 自己的記錄，沒有這條拒絕時，轉型內這樣的記錄會通過關卡；`<stdarg.h>` 與 `va_list` 不會寫出這兩個標籤）、
- 只有一個工具列出的專案記錄（未使用的區域 struct、無名 struct 型別的未使用靜態物件）、
- 本步驟無法歸屬到單一 CBMC 記錄的記錄（一個單元內同一標籤有兩個記錄，而其中一個的標籤寫在關鍵字的下一行：CBMC 回報關鍵字所在的行，clang 回報標籤所在的行；沒有 typedef 名稱、也不是按值成員的無名記錄，它與另一個同種類、同成員名稱的無名記錄同在一行，或該行沒有這樣的 CBMC 記錄，而且有另一種佈局的無名記錄與它成員名稱相同：例如在一張 `double value` 的查找表旁邊的第三張 `static const struct { const char *name; int value; } t[]`，或 `<stdlib.h>` 之後的 `struct { int quot; int rem; }`，因為 `div_t` 和 `ldiv_t` 的成員名稱相同，或巨集在同一行為幾個大小不同的型別 `T` 展開出的 `static struct { T value; int set; } name;`）、
- 專案檔案中探針無法拼寫的型別名稱（含有字母、數字、底線以外的字元：`w$cell`）或 CBMC 所分析的文字中沒有的型別名稱、
- 除錯資訊中的 `_Atomic` struct、union 或複數型別（作為成員、typedef、程式使用的物件或指標目標：clang 會把這類型別填充並對齊到無鎖大小，3 位元組的 struct 變成 4 位元組，CBMC 不會，而除錯資訊不記載填充後的大小；兩個工具佈局相同的 `_Atomic struct { int a; }` 同樣被拒絕）、
- `compile.flags` 中的 `-emit-llvm`（目的檔成為沒有除錯資訊節的 LLVM bitcode；`-flto` 和 `-fembed-bitcode` 只在這次編譯中被關閉）、
- 會改寫除錯資訊中名稱的 `compile.flags`（`-fdebug-prefix-map=`、`-ffile-prefix-map=`、`-fdebug-compilation-dir=`、`-ffile-compilation-dir=`、`-gcodeview`）、
- clang 前處理文字中不符合「行號、可選的雙引號檔名（不含控制字元，跳脫只能是 `\\` 和 `\"`）、旗標數字」形狀的行標記、
- 本步驟無法歸屬的除錯資訊（編譯目錄不是本次執行的快照、單元以另一個檔案命名、記錄位於沒有任何行標記提到的檔案、編譯前處理文字所得的記錄與編譯原始檔所得的不同、讀取器無法完整讀懂的輸出或佈局清單（記錄清單在某個條目中間結束，或缺少 clang 在每個 x86-64 單元中自己宣告的兩個記錄之一）、目的檔不是 64 位元 x86-64 ELF（`llvm-dwarfdump` 必須印出 `file format elf64-x86-64` 與 8 位元組的位址；`-m32` 與 `-m16` 產生 `elf32-i386`，而 CBMC 以 64 位元目標建模；這項判斷不使用記錄清單，因為原始碼中的字串可以在清單裡多寫出一個條目）、沒有目的檔）、
- CBMC 在探針文字上執行失敗（例如專案文字寫出只有 clang 的標頭檔才補全的型別），
- 以及缺少 `llvm-dwarfdump`、其 LLVM 主版本與 clang 不同或讀不出 clang 的版本（用 `LEANC_LLVM_DWARFDUMP` 指定該程式）。

本步驟的某次工具執行超過關卡的時間限制時，以 `TIMEOUT`（而不是 `ERROR`）取代通過。本步驟不比較：harness 單元；對變數要求的對齊（物件的 `__alignof__`）；區塊作用域記錄以及沒有 typedef 名稱的無名記錄的對齊（其大小與成員會比較）；在專案檔案中沒有檔案作用域名稱的型別（`va_list`、向量型別，以及只出現在運算式內、只出現在程式僅測量其大小的物件中、或只作為單元宣告但從未定義的函式的回傳型別（`sizeof(mk())`）的 `_Atomic` struct 型別）；被某個 `compile.flags` 項目改變大小、且沒有任何被比較的記錄或 typedef 帶有的型別（這樣的項目由 `compile.flags` 檢查拒絕）；受保護標頭檔只對 CBMC 宣告、且與另一個記錄同在一行的記錄（配對假設兩個工具讀到相同的宣告；[上面的程式文字比較](gate-cbmc.zh-Hant.md#程式文字cbmc)會拒絕這樣的單元）；大小、位移和對齊以外的任何差異。凡是程式文字寫出這些型別的大小或對齊之處，由[下一列](#大小常數cbmc)比較。`wp` 和 `lean` 關卡沒有這項檢查，且這項比較只在 Linux x86-64 上測量過

### 大小常數（CBMC）

關卡原本會通過時，比較每個可編輯原始檔與 harness 中，專案檔案各行上每個 `sizeof`、`_Alignof`、`__alignof__` 與 `offsetof` 的值；`inductive` 關卡在編譯任何內容之前對其 harness 做同樣的比較。clang 從它讀到的文字（見上面的「[程式文字](gate-cbmc.zh-Hant.md#程式文字cbmc)」）計算這些值；接著 clang 與 CBMC 都必須接受各自文字的一份副本，其中每個這樣的運算式都與它的值核對，CBMC 拿到的是 verify 執行所讀的文字。CBMC 算出不同的常數時為 `ERROR`（`TOOL_ERROR`，`constant-agreement` 診斷），訊息寫出該運算式、所在行與兩個值：`sizeof(va_list)` 在 clang 中為 24、在 CBMC 中為 8。即使該值沒有害處，程式仍被拒絕。

除 `sizeof(va_list)` 外已測得：向量型別的 `_Alignof`、clang 會填充的 `_Atomic` struct 的 `sizeof`、運算元為 `char` 或 `short` 的 `sizeof(c ? a : b)`、函式的 `sizeof` 或 `__alignof__`、packed 成員或 CBMC 不套用其對齊屬性之變數的 `__alignof__`。同為 `ERROR`：clang 算不出常數的運算式（harness 中變長陣列的大小，或 harness 中 `n` 為變數的 `offsetof(struct m, d[n])`）、只有 clang 能摺疊其下標的 `offsetof`（`const` 變數），以及含有這類運算式的單元中以 `leanc_constant` 開頭的專案名稱、或定義了列舉常數的 `assert` 條件（glibc 把條件寫兩次）。

可編輯原始檔中下標為變數的 `offsetof` 不在此比較，列在 `details.constants`；其型別已由記錄佈局步驟（[上一列](#記錄佈局cbmc)）比較。出於其他原因的判定（反例、無法下結論的原因）都不經過本步驟，沒有寫出這類運算式的單元不需要額外執行。不比較：沒有以這些字詞寫出的大小（`va_list` 陣列兩個元素之間的距離：這樣的程式仍可能是 `VERIFIED_BOUNDED`）、系統標頭檔各行上的運算式，以及位於 CBMC 忽略之處的運算式，例如成員、typedef 或變數上的 `aligned(...)` 引數或 `_Generic` 未選取的分支

## 型別與轉換

### 列舉、位元欄位、union（CBMC）

CBMC 5.95.1 把每個列舉運算元都當作 `int` 計算；沒有負的列舉常數時，clang 與 gcc 使用 `unsigned int`。因此對第一個列舉常數，`mode - 1 >= 0` 在建置中為真，在 CBMC 中原本為假。如果一個列舉常數排在放不進 `int` 的列舉常數之後，CBMC 給它的型別也與 clang 不同（`enum { ALL = 0xFFFFFFFF, FIRST = 1 }`：`0 - FIRST < 0` 在 CBMC 中原本為假）。對位元欄位指定（`=`、`+=`、`++s.b` 等）這個運算式的值，在 CBMC 中是宣告的型別，在建置中是依寬度提升後的型別：`unsigned level : 3` 時 `(s.level = x) - 3 < 0` 在 CBMC 中原本為假。

Lean C 讀取 clang 對每個單元（可編輯原始檔、harness、inductive harness）文字的語法樹，在每個列舉運算元、這類列舉常數的每次使用和位元欄位的每個這種值外加上到建置所用整數型別的轉換。CBMC 讀取轉換後的副本（`build/cbmc/verify_converted/`、`build/cbmc/vacuity_converted/`）。以 clang 未最佳化的程式碼做兩次比較來檢查副本：它必須與原文字產生相同的程式碼；把每個列舉型別都改為有號後，程式碼也必須相同。無法證明時關卡不能通過（`ERROR` 並帶 `operand-types` 診斷，指明被拒絕程式碼的檔案與行，或程式碼不同的函式；或 `TIMEOUT`）；反例仍會回報，並同時指出這個問題，因為編譯出的程式可能沒有該反例。記錄佈局、這類運算元、`compile.flags` 項目與大小常數同時使一次執行不能通過時，摘要會逐一列出。

以下情況會被拒絕：

- 列舉型別有一個 `int` 與 `unsigned int` 都放不下的列舉常數；
- 列舉型別寫明了底層型別（`enum e : unsigned`）；
- 兩個同名（tag 相同）的列舉型別正負號或大小不同；
- `-fshort-enums` 且使用了任何列舉型別；
- 正負號會影響結果的列舉運算元出現在 `typeof`、`_Generic`、陣列大小、內建函式或行內組合語言中（請在該處轉換為 `unsigned int`）；
- 列舉型別、帶位元欄位的 struct 或 union，定義在型別轉換、`sizeof`、複合常值或參數列之內，例如 `(enum { OFF, ON })x`（請先單獨定義該型別）；
- 轉換為含有陣列或指標的 union，例如 `(union message)text`（請寫成 `(union message){.text = text}`）；
- 含有陣列或指標的 union 中，指定了對齊而大小不是該對齊倍數的成員，與更長的成員寫在同一個宣告中的指標，以及該 union 為 packed 時本身是位元欄位的成員（請把位元欄位放進一個 `struct`；其他情況請讓每個成員各有自己的宣告）；
- 對 `register` 列舉物件或與 `int` 等寬的列舉位元欄位使用 `<<=`、`>>=`，或使用以其他寬度計算的複合指定，例如 `+= 1L`（請寫 `x = x >> 1`）；
- 排在放不進 `int` 的列舉常數之後的列舉常數被用作陣列大小或指定初始化的索引，或它的名稱還指別的東西（請先宣告放得進 `int` 的列舉常數）；
- 可變長度陣列的大小中的轉換、呼叫、指定或複合常值（請先在變數中算出大小）；
- 對位元欄位使用 CBMC 以宣告型別計算的複合指定，而這可能存入別的值或隱藏 `int` 的溢位（`s.level /= n`、`int n` 時的 `s.level += n`、31 位元欄位的 `+= 1`；請寫 `s.level = s.level + n`；小常值、`c == 'x'` 這類比較、較小的無號運算元、`|=`、`&=`、`^=` 可以使用）；
- 位元欄位的名稱出現在 `typeof`、陣列大小或 `offsetof` 中（整個運算元就是一個成員的 `typeof`，例如 `typeof(p->len)`，可以使用，因為 clang 對位元欄位會拒絕它）；
- union 與其他值共用大括號的初始值（`union { unsigned char b[4]; unsigned all; } u = {1, 9}` 在 CBMC 中讓 `u.b[1]` 為零；`{0}`、`{{1, 9}}`、`{.all = 9}` 與 `.u.all = 9` 可以使用，但該清單不得對同一元素指定兩次），後面的值可能取代字串一部分的初始值（對整個字串、指標或數值指定兩次可以使用），或沒有指定符的字串緊接在指定的字元之後的初始值（`{.tag[1] = 'x', "ab"}`：clang 把 `"ab"` 存入 `tag`，CBMC 存入下一個成員）；
- 以及 clang 無法編譯的文字。

可選檢查看到的是建置的運算：`mode` 可以為 0 時 `unsigned-overflow` 會回報 `mode - 1`，`a` 可以小於 `b` 時會回報 `a - b`；`conversion` 會回報 `flags & ~FLAG`，因為 `~FLAG` 是負數；這與 `unsigned int` 運算元的情況相同。請寫 `(int)mode - 1`、`(int)a - (int)b` 和 `flags & ~(unsigned)FLAG`。同一步驟還會寫明初始化 `_Bool` 位元欄位的值的轉換：CBMC 只保留該值的最低位元，因此 `struct view v = {data, n, data};`（其中 `bool present : 1`）曾使 `present` 為假。對這類位元欄位使用複合指定會被拒絕，除非其值始終為 0 或 1：`v.seen |= i == 0` 可以接受，`v.seen |= flags & 4` 請寫成 `v.seen = v.seen | (flags & 4)`。

對含有陣列、或含有不同型別指標的 `union`，CBMC 原本讀到錯誤的值：在 CBMC 知道 `i` 時，`frame.words[i] ^= key` 對 `frame.bytes[0]` 改動兩次；`message.header.kind = kind` 之後 `message.raw[0]` 仍是舊值（超過 64 個元素的陣列）；對 `union { const struct unary *unary; const struct binary *binary; } as;`，經由 `node->as.binary` 的寫入會遺失，遞迴函式會讀到最內層呼叫的指標。副本把這種 union 的每個成員各放進一個 `union`，CBMC 於是讀取整個物件。若一個會呼叫自身的函式還取用自己的、含有這種 `union` 的物件的位址，由 `malloc` 記憶體區塊組成的樹可能需要數分鐘；請讓每個節點一開始就清零（`calloc`、`= {0}`）

### 溢位檢查、浮點轉換、舊式呼叫、位址（CBMC）

[上一列](#列舉位元欄位unioncbmc)的步驟在同一棵語法樹中讀取這些內容。`__builtin_add_overflow`、`__builtin_sub_overflow` 與 `__builtin_mul_overflow`：CBMC 5.95.1 先把兩個運算元轉換為結果型別再計算，建置則以精確值計算（結果為 `uint8_t` 時，300 + 0 只在建置中溢位）。結果型別放得下兩個運算元的所有值時接受該呼叫（`__builtin_mul_overflow(count, sizeof(int), &size)`、`__builtin_add_overflow(size, 16, &size)`）；否則請先檢查運算元的範圍再轉換，或使用更寬的結果。轉換為整數型別的浮點值：NaN 或超出該型別範圍的值是未定義行為，而 CBMC 會算出某個數且不回報，所以 `if (x < 0 || x >= 4) return 0; return table[(int)x];` 曾得到 `VERIFIED_BOUNDED`，儘管 NaN 會到達該表。

現在每個可編輯原始檔、標頭檔與 harness 中的這類轉換都會檢查，不需要在規格中要求，錯誤的轉換是反例（`arithmetic overflow on float to integer type conversion`）；存入位元欄位的值必須放得進它的寬度（5 位元的 `pixel.red = share * 32.0f` 在 `share` 為 1 時放不進：C 未定義，clang 存入 0，gcc 最佳化後的程式碼可能繼續用 32；要保留低位元請寫 `(unsigned)(share * 32.0f)`）。無法檢查因而拒絕的有：`x` 為浮點數、目標是 `_Bool` 或列舉或不能讀取兩次的 `n += x`（`*p++ += x`；請寫 `n = n + x`），以及值放不進該型別、或 Lean C 不計算的常數（例如靜態初始值或列舉常數）：它只讀取數字、列舉常數與 `+ - * /`，所以 `(int)(RATE * 0.02)` 可以接受，`(int)(sizeof(int) * 1.5)` 則拒絕（請直接寫出數字）。

經由沒有參數的宣告、帶引數的呼叫（`int above(); ... above(level)`、`int (*test)()`，或對以舊式寫法 `int above(x) double x; { ... }` 定義的函式寫 `(*above)(level)`）：建置原樣傳遞 `int`，CBMC 則把它轉換為參數的型別。除非同一檔案以與引數完全相同的型別定義該函式，否則拒絕；請為函式或指標的宣告寫上參數型別。帶 `_Bool` 或 `float` 參數的舊式定義在函式之內才縮小引數（300 作為 `_Bool` 變成 0，CBMC 則得到 1），所以除非引數已是該型別，這樣的呼叫也會被拒絕。由其他型別的指標（例如對 `int narrow(unsigned char)` 寫 `(int (*)(int))narrow`，或由 `void *`）得到的函式指標會被拒絕：除非型別相同，否則經由它的呼叫是未定義行為，而 CBMC 接受型別相近的函式。

指向存放函式指標的表或 struct 的指標會被接受。型別以 `typeof` 寫出的指標（`__typeof__(x) *p = malloc(n)`）在轉換時被拒絕，因為 Lean C 無法判斷它是否指向函式。把位址當作數使用（`(uintptr_t)p & 3`）：CBMC 給每個物件一個對所有型別都對齊的位址，因此處理未對齊起點的程式碼永遠不會到達。在可編輯原始檔、其標頭檔與 harness 中都拒絕，假設（`LEANC_ASSUME(((uintptr_t)p & 7) == 0)`）與成員的偏移（`(size_t)&((struct s *)0)->m`）除外；對齊檢查、位址的雜湊，以及把兩個位址當作數字比較的 `memmove` 也因此被拒絕。請只比較或相減指向同一物件的指標；要判斷兩個緩衝區是否重疊，請在其中一個上迴圈並用 `==` 比較（兩個物件之間的 `<` 未定義，會成為反例）；或對齊緩衝區中的偏移，並在 harness 中假設該緩衝區的對齊。

拒絕時為 `ERROR`，`operand-types` 診斷給出檔案與行；反例仍會回報。專案之外的標頭檔中沒有任何程式碼會執行的 `static` 函式不會導致拒絕。透過 union 把位址當作數讀取（存入的是 `value.text`，讀取的是 `value.number`；CBMC 取物件內的位置，常為 0，編譯結果取位址）沒有被證明不存在：判定列出每個與指標共用位元組而被讀取的數，並且在通過之前由 CBMC 尋找會在那裡讀到位址的輸入，再由原生重放執行。偵測不到：透過 `memcpy` 讀取的位址、以同樣方式讀取的 NaN 的位元（CBMC 給計算出的 NaN 的位元與 CPU 不同）、兩個字串常值之間的 `==`

## 陣列、物件與指標

### 長度未知的陣列、初始值（CBMC）

CBMC 5.95.1 依讀到程式碼時的宣告保留陣列。標頭檔中有 `extern uint32_t slots[];`，其下有內聯函式，而 `uint32_t slots[4];` 在引入它的原始檔中時，以計算出的索引寫入的值會遺失，越過末端的存取也不回報（`VERIFIED_BOUNDED`）。兩個 CBMC 關卡現在把長度寫入每個這樣的宣告，陣列由另一個檔案定義時也一樣。以型別名稱代替方括號的宣告，或者程式使用了某個陣列的元素、而沒有任何受檢查的檔案給出它的長度（只由測試 driver 定義的表格；只有可編輯檔案宣告的長度不算）時，關卡為 `UNKNOWN`，指出檔案與行號，並且不執行 CBMC（因此也不回報反例）：請在標頭檔中寫出長度，或在 harness 中定義該陣列。兩個檔案（包括 harness）為同一陣列宣告不同的長度時也一樣；測試 driver 的物件，其 struct 只由可編輯檔案寫出時也一樣。

只比較位址是可以的。harness 中的可變長度陣列可以有一個可變長度，即第一個（`char text[length][8];`），關卡會檢查它是正數（不檢查編譯後程式的堆疊是否容得下）。其他大小可變的型別以及這種陣列的 `sizeof` 為 `UNKNOWN`：請使用保存長度的變數、常數長度或 `malloc`。對浮點數做除法的長度或指定初始化的索引（`char text[(int)(a / b) + 1]`）也是 `UNKNOWN`，因為 CBMC 在那裡可能把商捨入錯誤：請先在變數中算好。兩種靜態物件也一樣：最後一個成員沒有長度卻有初始值（`{7, "ok"}`，CBMC 會丟掉），以及初始值取自名稱較後的物件的成員或元素（CBMC 依名稱順序設定物件）。

對一般的數（`static int size = rows * columns;`），關卡寫出它的值。CBMC 從別處取得的值與型別也是 `UNKNOWN`：超過 1000 個元素的陣列沒有自己的大括號，而第一個值不是 0（`struct { int cells[1001]; } t = {1};` 之後，每個元素在 CBMC 中都是 1；請寫 `{{1}}` 或 `{.cells[0] = 1}`）；先整個給出、後來只取代一部分的值（`{.p = q[0], .p.y = v}`；請在宣告之後再指定該成員）；以無名位元欄位開頭的 union 得到沒有成員名稱的值（請寫 `{.value = 1}`）；可變長度陣列與有初始值的變數寫在同一個宣告中，而 Lean C 無法把宣告拆開：在 `for` 的標頭中，或名稱之前有屬性、`typeof` 或型別定義（一般的 `int last = n--, a[n];` 以 `int last = n--; int a[n];` 檢查）；改變複合常值（`(int){n} = 5`，CBMC 改變的是 `n`）；函式外也有 `struct s` 時，函式中的 `struct s;`；以及在參數列、條件或其他運算式中定義、之後又在同一個函式中使用的 struct、union 或 enum（請在函式之前定義）。

### 跳過宣告的跳躍、指向多個物件的指標（CBMC）

[同一步驟、同一棵語法樹](#列舉位元欄位unioncbmc)。`goto` 或 `case` 標籤跳過某個變數的宣告，而該變數在標籤之後使用（`if (n == 3) goto started; unsigned total = 5; started: return total;`）：CBMC 5.95.1 在那條路徑上也讓 `total` 等於 5，建置在那裡則是任意值。拒絕（`ERROR`，`operand-types`）：請在跳躍或 `switch` 之前宣告該變數。以 `==` 或 `!=` 比較一個物件的結尾與另一個物件的開頭：CBMC 一律認為不相等，編譯後的程式卻可能得到 `left + 8 == right`；現在在每個可編輯原始檔、標頭檔與 harness 中，CBMC 會探索兩種結果，假設以及只由假設呼叫的 `static` 判斷函式除外。

值為任意、只由條件決定指向哪個物件的指標（`struct view v; LEANC_ASSUME(v.cell == first || v.cell == second);`）：CBMC 不知道是哪個物件，並丟棄經由該指標的每次寫入，所以錯誤的程式碼曾經通過。`cbmc` 關卡（`details.unknown_pointers`）與 `inductive` 關卡（摘要：檔案、行號與指標）以 `INCONCLUSIVE` 結束並指出該指標，或得到它的 `memcpy()` 等呼叫。請改用指定：`v.cell = nondet_bool() ? first : second;`；直接寫 `LEANC_ASSUME(v.cell == first)` 也可以。有假設查看位址時，由整數做出的指標（`(unsigned char *)address`）也一樣。

`inductive` 關卡拒絕每個由整數做出的指標，並依「[帶契約的迴圈改變了什麼](gate-inductive.zh-Hant.md#帶契約的迴圈改變了什麼)」一列所述拒絕寫入和重複讀取；在某條路徑上未指定值的指標（`int *at; if (open(&at) != 0) return -1; *at = 0;`）也算在內：宣告時請給一個值，例如 `0`。

### 整個陣列與原子內建函式（CBMC）

[同一步驟、同一棵語法樹](#列舉位元欄位unioncbmc)。CBMC 5.95.1 以兩個名稱記錄同一個陣列變數：整個陣列（`&rates`）與它的第一個元素；指標可能是其中任一個時（`rare ? (int *)&rates : &rates[1].id`），它讀寫了錯誤的元素。現在每個可編輯的原始檔、標頭檔與 harness 中的 `&rates`，以及陣列字面值或字串前面的 `&`，都以由第一個元素轉換而來的指標交給 CBMC。CBMC 仍持有同一個陣列的兩個名稱時（型別沒有普通名稱的字面值，`&(__typeof__(rates[0])[2]){ ... }`），兩個關卡都是 `INCONCLUSIVE`；請把該陣列宣告為變數，寫 `&` 加它的名稱。

三種原子內建函式以編譯結果的意義寫出：結果寫到新值或目標所在位置的 `__atomic_exchange`、`float` 與 `double` 的 `__atomic_compare_exchange`（編譯結果比較位元組，所以 `0.0f` 不等於 `-0.0f`）、有號數的原子加減（會迴繞；規格要求 `conversion` 或 `unsigned-overflow` 檢查時除外，CBMC 仍會回報迴繞）。原子與溢位內建函式讀寫的每個指標都必須留在它所指名的成員陣列內。`inductive` 關卡拒絕原子內建函式（接受 `__atomic_test_and_set`），以及其 harness 會執行到的記憶體柵欄與 `__atomic_clear`：該關卡是 `INCONCLUSIVE` 並指出每一處。請不用它來寫該存取，把柵欄移到 harness 不會執行到的函式，或不使用該關卡。

### 空指標檢查之後的指標（CBMC）

指標可能為 `NULL` 時，CBMC 5.95.1 也會走空指標的路徑，而在那裡讀到的指標（`if (!list || !node) return -1; list->tail->next = node;` 中的 `list->tail`）沒有已知的物件。程式中沒有任何地方比較兩個指標、查看位址或把指標當作別的東西處理時，這沒有影響：只有在前一次存取已經檢查失敗之後，執行才會到達那裡。除此之外，[上一列](#跳過宣告的跳躍指向多個物件的指標cbmc)會拒絕的程式會再驗證一次：這次執行在每次經由指標的存取之前，證明該指標不是 `NULL`，並且 CBMC 用的正是它指向的物件與元素。這也包括在記錄自帶文字或數字的串列、樹或雜湊表中逐個尋找（`while (node && strcmp(node->name, name)) node = node->next;`，`printf("%s\n", node->name)` 亦然），而此前以長度未知的 `memcpy`、`memset` 或 `snprintf` 寫入過某筆記錄：CBMC 還會走最後一筆記錄之後的各輪，而沒有任何執行會到達那裡。把指標當作別的東西處理的程式總會有這第二次執行：逐位元組複製指標（可處理任何大小項目的排序或交換）、從 union 中 `double` 或整數旁邊讀取指標、以 `memcmp()` 比較指標、在指標的低位保存標記，或從成員走到包含它的結構；以 `memcpy()` 或 `memmove()` 把含有指標的記錄或陣列複製到整個變數或其成員以外的地方時也一樣（`memcpy(&table->entries[table->used++], entry, sizeof *entry)`；賦值 `table->entries[table->used++] = *entry;` 不需要第二次執行）。

CBMC 曾保留這種指標的舊位移，把值寫進錯誤的元素（這樣排序之後的 `queue[0]->runs++`），或在比較兩個指標之處走錯分支；第二次執行在每次存取處證明所用的元素。無法證明時（按位元組交換、指標指向同一陣列的排序），再執行一次，由指標本身決定位置，耗時更長。這類正確的程式碼大多可以通過。各次執行都無法證明所用的元素時（按位元組交換含有指標的記錄，又經由型別轉換存入成員比指標小的結構），程式被拒絕。第一次執行的反例若在證明了每個元素的執行中不再出現，拒絕訊息會指明它，但不算反例（`UNKNOWN`）；與拒絕一同回報的反例仍可能不是建置的行為。

只寫入指標一部分的 `memcpy`、`memmove` 或 `memset`（`memcpy(&to, &from, sizeof *to)`、`memset(&log->last, 0, sizeof *log->last)`）會回報為錯誤，指標由 `typedef` 或 `__typeof__` 命名、或長度計算的是另一個同名型別時也一樣。其他只寫入指標一部分的寫入，會讓 CBMC 繼續使用原來的指標或另一個指標：位元組數寫錯的迴圈、經由 `int`（型別轉換，或比旁邊的指標小的 union 成員）、經由型別轉換存入並在指標中間結束的結構、`memset((char *)entry + 4, 0, 8)`、`memcpy(entry + 1, bytes, 4)`。

程式文字不能排除這種寫入時，CBMC 會多執行一次（`details.raw.parts`），尋找程式在只寫入一部分之後讀取的指標。找到時關卡不通過：`INCONCLUSIVE`，並指出讀取的行號（`details.pointer_parts`），從不作為反例。沒有人當作指標讀取的部分不成問題：union 中與名稱並列的數（由標記說明哪一個有效）、在指標旁邊清零的計數器、逐位元組完整複製或交換的記錄。在這樣的程式中仍被拒絕，因為 Lean C 不追蹤該值：寫在另一個值的大括號中的記錄（`struct pair p = {token, 1};`；請寫 `p.token = token;`）、傳給 `...` 的記錄，或作為呼叫結果的一部分讀取的記錄（請先把結果存入變數）。偵測不到：由程式計算出的兩半，或由呼叫以數的形式傳遞的兩半拼成的指標，以及只出現在 `inductive` 關卡 harness 中的這種寫入。

所有檢查都成立時，由第二次執行給出判定（`cbmc` 關卡：`details.raw.pointers`）；有一項失敗時，程式不通過驗證，並指出行號；這次執行達到 `timeout_s` 或 `memory_mb` 時，關卡會如實說明（`TIMEOUT` 或 `ERROR`；第一次執行已有反例時是一則 note，該反例可能不是建置的行為）：這時還沒有對該指標作出判斷。第二次執行可能比第一次久得多（向搜尋樹插入四個鍵時測得：2 秒與 100 秒），也可能需要更多記憶體；未到達程式碼的列表與原生重放使用不含這些檢查的程式。`inductive` 關卡還會在迴圈之前檢查其契約所經由的指標。仍然拒絕：

- 只由條件選定的指標（按位元組比較也算），
- 在位址可能離開其所命名的位置、因而可能寫壞半個連結的程式中這樣的尋找（程式使用存在記憶體裡、指向結構內陣列的指標，如 `cursor->at[i] = 0`，或把最後一個陣列長度為 `[]`、`[0]` 或 `[1]` 的結構放在其他資料之前；
  - 移動單一成員的位址、把它變成指向另一型別的指標或交給函式庫函式；
  - 把這樣的位址存進結構、陣列或靜態變數，或交給經由函式指標的呼叫，同時又移動某個同型別的指標（`ages[n / 2]`）；
  - 經由指標把一種資料當作另一種使用，例如把結構疊在文字上，或在同一個 union 中放兩個不同型別的指標（`const char *` 與 `const struct node *` 也算）；
  - 在同一個 union 中把文字放在指標旁邊；
  - 在假設中經由指標寫入；
  - 以 packed 壓緊含有指標的結構；
  - 在同一個檔案裡讓結構與另一個型別同名；
  - 或以 Lean C 不知道會留在原處的其他方式寫入，例如把同一個堆積區塊當作兩種結構使用；
  - 任何檔案中有一處就足夠，訊息會指出原因（`details.links_may_be_cut`）；
  - 請在寫完旁邊的位元組之後再設定連結，複製固定數目的位元組，或直接以索引存取該陣列；
  - 程式自己的函式若只讀寫該成員，例如 `read_number(text, &c->age)` 中的 `*out = value;`、`memset(&n->count, 0, sizeof n->count)`，以及成員是結構時的 `memcpy(&n->rec, rec, sizeof *rec)`，都沒有問題，但把位址連同長度再交出去的函式不行，例如包著 `memcpy` 的 `fill(&n->count, &five, sizeof five)`），

  其中包括以記錄的成員作連結、再以 `offsetof`（`container_of`）走回記錄的串列，只要其順序取決於開放的輸入（從不屬於任何記錄的連結走回去會寫壞另一個連結的一半；請以指向記錄本身的指標 `struct job *next;` 相連），以及把文字放在記錄之後 `p->key = (char *)(p + 1)` 的雜湊表（請寫成最後一個成員 `char key[];`，或給它自己的區塊），
- 逐位元組複製到沒有初始值的變數（`const char *name;`）、再交給 `printf`、`snprintf` 或同類函式使用的指標（請寫成 `const char *name = 0;`），
- 分成兩個 32 位元的一半來複製、而 CBMC 記著錯誤元素的指標，
- 以及 `inductive` 關卡中，經由複製過、而 CBMC 記著錯誤位移的指標讀取的迴圈契約。

只經由 `double` 到達某處的指標，CBMC 仍然不認識，因此這樣的程式碼也被拒絕；請把指標當作指標複製，在含有 `double` 的 union 中請把指標宣告在它前面。程式在存入指標之前就從 `calloc` 區塊中讀取的指標（在空表中尋找），對 CBMC 也是 `NULL`。在大小執行時才知道的區塊中，這只到程式寫入一個不是常數的值為止；程式在同一位置寫入第二個值時則完全不成立：這時這樣的程式可能以 `UNKNOWN` 結束或耗盡記憶體；請讓 harness 以常數大小呼叫 `calloc`

### 商、已結束的變數、字串常值、成員陣列、分離的名稱（CBMC）

CBMC 5.95.1 有五個錯誤會讓錯誤的程式碼以 `VERIFIED_BOUNDED` 結束，上游修正了其中一部分。(1) 被除數是次正規數、除數在 -0.5 與 0.5 之間的 `float` 或 `double` 除法，捨入錯誤。程式碼沒有排除這種情況時，關卡加上檢查；檢查不成立時關卡為 `UNKNOWN`（`details.cbmc_limits` 指出檔案與行號），不回報反例。請在除法之前檢查被除數或除數。CBMC 在讀取程式時就知道的兩個數用另一條規則相除，商可能低一個單位（`1.29f / 0.33f`）；現在這樣的商以更寬一級的型別計算。

(2) `goto` 離開區塊之後、沒有大括號的分支結束之後，區塊中的變數與複合字面值仍然存活，指向它們的指標仍然有效；`goto` 往回越過宣告之後，`goto` 後面的程式碼讀到另一輪的變數。現在這種使用是反例，程式碼讀到的是自己那一輪的值；區塊的其餘部分每一輪各展開一次，檢查時間因此增加；從迴圈中往回跳出的 `goto` 會把兩者的輪數相乘地展開，可能耗盡記憶體（請改寫成一個迴圈，或在 `verification.unwindset` 中為兩個迴圈之一單獨設定上限）。離開 `do` 迴圈的 `goto` 或 `return` 在後面某一輪必然發生時，先前由迴圈條件離開的路徑曾全部遺失；現在會探索它們。

(3) 寫入字串常值或具有靜態儲存期的 `const` 物件不會被回報，程式則會當掉。這種寫入現在是反例，經由去掉 `const` 的型別轉換、經由 `strchr` 的結果，以及在 `strcpy` 或 `memcpy` 中寫入也一樣；沒有任何寫入經過的 `char *` 指向常值可以接受。如果常值傳給函式指標、對應的參數不是指向 `const` 的指標，而程式又把會寫入的函式庫函式（例如 `strcpy`）當作值使用，關卡為 `UNKNOWN`；請以名稱呼叫該函式。

(4) 從一個成員陣列或一列走到下一個的指標（`int *p = &grid.cell[0][0]; p[k] = 0;`）會遺失寫入。CBMC 現在先得到算好的位址，給出與建置相同的值，因此以前被它誤判的正確結果可以通過；除了存取整個結構的位元組（`(unsigned char *)&header`，結構由系統標頭檔宣告時也一樣），C 標準沒有定義這種存取；離開成員的，Lean C 會回報，在同一表格內繼續的則不會（見「[CBMC 漏掉的檢查](gate-cbmc.zh-Hant.md#cbmc-漏掉的檢查)」一列）。結構表格的檢查時間可能增加到三倍。從一個成員中間開始、越過它的結尾的寫入（`*(struct pair *)((char *)&message + 4) = pair;`）會遺失前一部分，把較短的結構寫到較長結構的開頭則讓其餘成員變成任意值。

在長度執行時才知道的堆積區塊或陣列中，只涵蓋位元欄位一部分的寫入（`((unsigned char *)entries)[5] = byte;`）會存入錯誤的位元；這種程式的堆積區塊現在由位元組組成。CBMC 這樣遺失寫入的位元組時，`cbmc` 關卡以精確計算該寫入的方式把程式再驗證一次（note 指出行號；只有寫入精確的執行才算數，[上一列](#空指標檢查之後的指標cbmc)另加的執行也一樣），`inductive` 關卡再建置一次；在那裡，涵蓋兩個成員各一部分的 assigns 項仍為 `INCONCLUSIVE`：請寫出各個成員。

(5) 一個名稱由一個檔案私有（`static`、它用到的 `typedef`、帶函式本體的 `extern inline`）、又由另外兩個檔案共用時，CBMC 給這兩個檔案各自的物件。Lean C 讓 CBMC 在讀過另一個檔案之後才讀含私有名稱的檔案，物件就保持完整；幾個檔案的私有名稱互相形成環，或歸納 harness 自己有這樣的私有名稱時，關卡停止（`ERROR`；`cbmc` 關卡附診斷 `private-name-splits-shared-one`）：請替私有的那個改名。Lean C 的函式庫文字最先讀入，因此 `cbmc` 關卡也拒絕以 `leanc_` 開頭、由兩個檔案共用的名稱（`shared-name-of-lean-c`）。CBMC 還會合併 C 不允許不同的宣告，因此一個檔案以不同於定義的型別宣告函式或物件（`incompatible-declarations`：為傳回 `unsigned char` 的函式寫 `bool is_set(unsigned)`；CBMC 會轉換傳回值，機器碼不會；或為舊式定義 `int is_full(area) float area;` 寫 `int is_full(float)`，而該定義收到的是 `double`：請以原型寫出定義），或物件在定義處是 `const` 而宣告沒有寫 `const`（`const-object-declared-without-const`）時，關卡不會通過（`ERROR`）；請讓這些檔案包含同一個寫有該宣告的標頭檔。

同樣以 `operand-types` 拒絕並指出檔案與行號：函式之外、常數物件背後可以改變的複合字面值（`static struct s *const p = &(struct s){1};`：寫入之後 clang 仍讀到第一個值；請給物件一個名稱，或把字面值設為 `const`；`wp` 關卡為 `INCONCLUSIVE`）、保留指向傳回的結構中陣列的指標（`int *p = make(k).text;`；請先把結構存入變數）、任何計算的 `goto`（請改用 `switch`）、陳述式運算式內往回的 `goto`、迴圈條件或步進中的 `break` 或 `continue`（`while (({ if (busy) break; n > 0; }))`：建置離開的是這個迴圈，CBMC 離開的是外層迴圈）、在條件中保留複合字面值的指派、向量除法、`*p++ /= y`，以及指向以 `__typeof__` 寫出元素型別的靜態陣列的指標（clang 的語法樹不說明它是否為 `const`；請寫出型別名稱）。未偵測：寫入自動儲存期的 `const` 物件或另一個物件的 `const` 成員、自行改變的 `volatile` 物件

## 值、呼叫與順序

### CBMC 編造的值、C 中並不存在的溢位（CBMC）

CBMC 5.95.1 無法計算某個運算式時會改用任意值，只輸出一則警告。正確的程式可能因此被否定，沒有任何執行能通過的 harness 也可能看似到達。作出判定的執行或 vacuity 執行中有這樣的值時，`cbmc` 與 `inductive` 關卡以 `UNKNOWN` 結束：既不回報成功，也不回報反例，`details["arbitrary_values"]` 指出該運算式，CBMC 有提供時也指出檔案與行號。Lean C 會寫出造成此問題的轉換：當作浮點數使用的 `bool` 或列舉位元欄位（`s.valid * 0.5f`）、以浮點數初始化的位元欄位（`{.percent = share * 100.0}`），以及 `s.percent += share`。

CBMC 也無法讀取大小不是常數的堆積區塊中只有一個位元組、含位元欄位的 struct（`uint8_t alive : 1, age : 7;`）；此時 `cbmc` 關卡為每個出現的大小各用一個區塊驗證程式，最多 125 位元組。更長的區塊以及 `inductive` 關卡，請讓 harness 給該區塊常數大小。有兩種 `signed-overflow` 回報是錯的，現在依 C 的定義讀取：兩個指標相減結果為負的 `to - from`（指向兩個物件的指標仍會回報），以及 `char`、`signed char` 或 `short` 在極限值上的 `mark++` 或 `--mark`，C 以 `int` 計算後再轉換回來（類別 `conversion` 仍會回報）。

### 函式表的呼叫、參數、重複的存取、遞迴（CBMC）

CBMC 5.95.1 的另外四個錯誤。(1) 經由函式指標的常數表格或 struct 呼叫時，若其中除了 `NULL` 只有一個函式，它會改成直接呼叫：缺少的項目（`handlers[code](x)` 的該項為 `NULL`）、超出表格的索引，以及索引中的每個錯誤（`handlers[total / parts](x)`）都曾通過；表格中的指標所指的 struct 有一個不是常數時，還可能執行與編譯出的程式不同的函式。現在先把指標讀入變數，所以這些都是反例；不會失去檢查的呼叫保持原樣，例如經由在同一檔案中初始化、且列出兩個函式的表格。

(2) 它不結束任何參數：指向參數的指標，或指向以值傳遞的結構中陣列的指標（`return person.name;`），在返回之後仍然有效。取得這種位址的函式現在使用一份隨呼叫結束的複本；每次這樣的呼叫占用 CBMC 256 個可取址物件中的一個，有數百次呼叫的程式可能需要更大的 `verification.object_bits`。若 `...` 之前的最後一個參數既是 `va_start` 的引數又被取址，該單元被拒絕；請自己先把它複製到變數。

(3) 在區塊內檢查過的存取，在區塊結束之後不再檢查；凡指標可能指向內層區塊的變數或字面值，各次執行傳入 `--retain-trivial-checks`，保留每一項檢查。(4) 會呼叫自己的函式中，一個運算式裡的兩次呼叫（`n < 2 ? n : fib(n - 1) + fib(n - 2)`、樹的總和或高度），若運算式位於 `?:`、`&&` 或 `||` 的分支、沒有大括號的陳述式，或在跳躍之後，會失去第一個結果，正確的程式因此被反駁；現在這些部分各自放在一個區塊中。被 `goto` 或後面的 `case` 跳過宣告的變數也會這樣失去它的值，而且錯誤的程式可能通過：若它在兩個分支之一中被改變，另一個分支的值就代表兩者。

現在它宣告在所在區塊的開頭。做不到時（跳入該區塊、型別在跳躍之後才宣告、超過 64 個元素且有初始值的陣列），若該變數會被改變，該單元被拒絕：請在跳躍之前宣告它。仍會被反駁的：保留複合字面值位址的分支，或被跳過的這種陳述式；請讓該字面值成為一個變數

### 求值順序（CBMC）

C 沒有規定運算子的運算元、呼叫的引數、賦值的兩邊以及初始化清單各個值的求值順序。CBMC 5.95.1 在運算式裡所有的呼叫、遞增遞減和賦值之後才讀取普通運算元，clang 由左到右，gcc 從最後一個引數開始：對 `x + next(&x)`，CBMC 加的是改變後的 `x`，clang 加的是原來的 `x`，因此以這種方式計算的索引曾得到 `VERIFIED_BOUNDED`，編譯出的程式卻越界讀取。`cbmc` 關卡讀取可編輯原始檔與 harness 的 clang 語法樹（`inductive` 關卡讀取它自己的 harness），追蹤其中有函式本體的每個被呼叫函式；這種運算式的一部分改變另一部分所讀取或改變的內容時，關卡以 `UNKNOWN` 結束。如果只是由指標或索引指出的兩個位置可能相同（`b->bytes[b->used++] = data[i]`、`*out->at++ = *in->at++`），這兩個關卡改為在運算式之前加入檢查：CBMC 對每次執行證明被改變的位置與被使用的位置沒有共同的位元組，因此任何順序的結果都相同；有共同位元組的執行使關卡以 `UNKNOWN` 結束。

可能不執行的部分（`i < n ? data[i] : 0`）與被呼叫函式使用的記憶體以整個物件比較。改變自己所初始化物件的初始值也會被拒絕（`struct window w = {.skip = 0, .n = trim(&w)};`），在這兩個關卡中，讀取同一個賦值已經取代的成員的結構字面值也一樣（`s = (struct pair){s.b, s.a};`：CBMC 先存入第一個成員才讀取第二個值；請先把字面值存入另一個變數；`*out = (struct pair){in->a, in->b};` 會加入上述檢查，只有 `in` 就是 `out` 時才以 `UNKNOWN` 結束）。摘要指出檔案、行號與互相衝突的內容，`details.evaluation_order` 指出檔案與行號，受保護標頭檔與 harness 中的也一樣；反例照常回報。請先用單獨的敘述算出其中一部分，例如呼叫的傳回值。

呼叫其中沒有函式本體的函式視為改變所有記憶體（`nondet_*`、`strlen`、`abs`、字元函式等少數除外；程式用到 `errno` 時 `malloc`、`strtol` 與列印函式會改變它，`printf`、`puts`、`putchar`、`fprintf`、`fputs`、`fputc` 與 `putc` 不改變其他東西，`free` 改變所給的區塊，`memcpy` 與 `strcpy` 只改變第一個引數所指的內容，`strtol` 此外只改變所給的結尾指標），透過指標的呼叫可能到達程式取過位址的每個函式，被呼叫函式透過參數所做的改變視為改變它收到的整個物件，成員只與同一指標之後或同一變數之中的其他成員不經檢查就算分開，由某個成員加上偏移量到達的位置（`(&p->x)[1]`、`*(p->item + i)`）除外：使用區域索引與指標的 `a[i++] = b[j++]`、`*p++ = *q++`，`s->item[s->top++] = v`、使用常數表的 `s->data[s->len++] = hex[v]`、從不取位址的 `static` 計數器、兩個只讀取的呼叫，以及用在兩個變數上的 `push(&s, v) == model_push(&m, v)` 都不經檢查就通過。

`next(r) | next(r) << 8` 會被拒絕，位置無法在運算式執行之前指出的運算式也一樣：被呼叫函式經由它自己移動的指標或參數、或在另一個指標之後找到的指標到達的記憶體，以及透過函式指標呼叫的函式從引數讀出的指標（對 `s->data[s->len++] = next(r)`，`next` 傳回 `r->text[r->at++]` 時加入檢查，傳回 `*r->at++` 時拒絕）、位元欄位、`volatile` 物件、列舉型別的索引。複合賦值（`sum += next(&sum)`）可以接受，因為 CBMC、clang 與 gcc 都最後才讀取它的目標。沒有可讀的語法樹時關卡不會通過（`TOOL_ERROR` 或 `TIMEOUT`）
