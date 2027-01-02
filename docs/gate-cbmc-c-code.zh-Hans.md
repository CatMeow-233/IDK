# `cbmc` 关卡：CBMC 读法不同的 C 代码

[README](../README.zh-Hans.md) · [English](gate-cbmc-c-code.md) · **简体中文** · [繁體中文](gate-cbmc-c-code.zh-Hant.md)

CBMC 5.95.1 对某些 C 代码的计算与编译器不同，因此错误的程序可能通过，正确的程序可能失败。本页列出 Lean C 已知的情形：如何测得、关卡如何处理，以及怎样写才能让两边一致。请直接阅读关卡消息所指的那一节；该关卡的其余部分见[运行、harness 与重放](gate-cbmc.zh-Hans.md)。

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](limitations.zh-Hans.md)中。它们都不会把失败变成成功。

每一节原本是同一张表格中的一行，所以文中把各节称为“行”；链接指出所指的是哪一节。

目录：

- [词、布局与大小](#词布局与大小)
  - [CBMC 丢弃的词（CBMC）](#cbmc-丢弃的词cbmc)
  - [记录布局（CBMC）](#记录布局cbmc)
  - [大小常量（CBMC）](#大小常量cbmc)
- [类型与转换](#类型与转换)
  - [枚举、位域、union（CBMC）](#枚举位域unioncbmc)
  - [溢出检查、浮点转换、旧式调用、地址（CBMC）](#溢出检查浮点转换旧式调用地址cbmc)
- [数组、对象与指针](#数组对象与指针)
  - [长度未知的数组、初始值（CBMC）](#长度未知的数组初始值cbmc)
  - [跳过声明的跳转、指向多个对象的指针（CBMC）](#跳过声明的跳转指向多个对象的指针cbmc)
  - [整个数组与原子内置函数（CBMC）](#整个数组与原子内置函数cbmc)
  - [空指针检查之后的指针（CBMC）](#空指针检查之后的指针cbmc)
  - [商、已结束的变量、字符串字面量、成员数组、分离的名称（CBMC）](#商已结束的变量字符串字面量成员数组分离的名称cbmc)
- [值、调用与顺序](#值调用与顺序)
  - [CBMC 编造的值、C 中并不存在的溢出（CBMC）](#cbmc-编造的值c-中并不存在的溢出cbmc)
  - [函数表的调用、参数、重复的访问、递归（CBMC）](#函数表的调用参数重复的访问递归cbmc)
  - [求值顺序（CBMC）](#求值顺序cbmc)

## 词、布局与大小

### CBMC 丢弃的词（CBMC）

CBMC 5.95.1 把 `__aligned`、`__aligned__`、`__cdecl__`、`__clrcall`、`__w64`、`_cdecl`、`_fastcall`、`_stdcall` 当作它会忽略的关键字，把 `__CPROVER_thread_local` 当作存储类关键字，而且不给任何消息；clang 18 则把它们都编译成普通名称。对那八个被忽略的词实测：以这些词命名的结构体字段不会出现在 CBMC 分析的结构体里（`sizeof` 和其后的偏移量就与编译出的程序不同），参数会失去名称，没有初始值的变量会消失，以这些词命名的 struct、union 或 enum 标签会连同用它声明的变量一起消失，以这些词命名的最后一个枚举常量会消失，`a + __w64 + b` 被读成 `a + (+b)`。

`typedef size_t __CPROVER_thread_local;` 会让每个使用该 typedef 的声明变成 `int`。其他测量过的用法是 CBMC 解析错误（有初始值的变量、函数名、标号、带值的枚举常量、名为 `__CPROVER_thread_local` 的字段）。在 CBMC 分析任何东西之前，`cbmc` 关卡在 `cbmc --preprocess` 为每个单元（每个可编辑源文件和 harness，连同它们包含的所有头文件，也包括 vacuity 文本）输出的文本中，按完整标识符查找这些词。命中即为 `cbmc-silent-word` 诊断，`cbmc` 为 `ERROR`（`TOOL_ERROR`）。查找读的是字符而不是 C 记号，所以拼出这些词的字符串字面量、`#pragma` 行或文件名也会被拒绝：按 C 词法跳过字面量的查找，会漏掉 `__attribute__((note('??/'')))` 之后被丢弃的字段，而 clang 和 CBMC 都把那段文本读作代码（实测）。

唯一的例外是作为属性名的 `__aligned__`：紧接在 `__attribute__((` 或 `__attribute((` 的 `((` 之后，或在该列表中的逗号之后，并且它在列表中之前只有名称、数字、逗号、圆括号、`*`、`+`、`-` 和空白，往回最多 256 个字符，而且该 `__attribute__` 所在行在它之前没有 `#`（往回最多 4096 个字符）；系统头文件会这样用。这里的空白指空格、tab 或换行（在换页、垂直制表或回车字符之后，该名称会被报告）；`__attribute__` 与它的两个圆括号之间可以有空白，只要 `__attribute__` 的起点在列表之前最多 64 个字符。`#` 这个条件来自实测：`#pragma` 行可以以 `__attribute__((` 结尾，下一行名为 `__aligned__` 的字段 clang 会保留，CBMC 会丢弃。

`__cdecl`、`__fastcall`、`__stdcall`、`__thiscall`、`__vectorcall` 不在清单中：clang 18 和 CBMC 一样会丢弃它们。清单已对照 CBMC C 扫描器的 281 个标识符形关键字（取自 CBMC 6.6.0 的源码；手头没有 5.95.1 的源码），每个词分别作为变量、参数、字段和 typedef 名称测量：除清单外，clang 保留为名称而 CBMC 不给消息就改掉的词只有严格 `-std` 下的 `asm`；gcc 会拒绝那段文本，`cbmc` 关卡随之为 `INCONCLUSIVE`（对 harness 和受保护头文件中的 typedef 实测）。已知限制，本规则检测不到（在可编辑源文件及其头文件中，这些对齐差异由[下面的记录布局比较](#记录布局cbmc)拒绝；在 harness 中只比较程序文本写出的大小）：CBMC 忽略不带参数的对齐属性（`__attribute__((__aligned__))` 或 `((aligned))`：clang 对齐到 16，CBMC 不对齐），它对其他对齐要求的读法也与 clang 不同；实测：结构体成员上参数是表达式而不是数字时会被忽略（`__aligned__(4 * 2)` 或 `aligned(4 * 2)`：clang 的 `sizeof` 是 16，CBMC 是 2），用作成员的 typedef 上的这种属性和 `_Alignas(long)` 也一样，而同一成员上有两个对齐属性时，CBMC 取最后一个，clang 取较大的；以及让 clang 与 CBMC 读到不同文本的已批准文件（受保护头文件或 harness；本规则看不到，由程序文本比较拒绝），在受保护头文件中实测了两种做法。

三字符组：clang 的 ISO 模式会替换它们，CBMC 使用的 gcc 预处理不会，所以在 `//??/` 之后两者对哪些文本是代码看法不同；预处理文本里可以是一个真正的 `__aligned__` 属性，而 clang 编译的是同名字段，同样的分歧不用清单中的任何词也能造成假成功。`#pragma` 行里的宏：写在 `#pragma redefine_extname a b` 之后的宏，gcc 的预处理会把它的展开结果当成代码打印出来，而 clang 和 gcc 作为编译器都忽略这些多余的记号；只存在于那段输出文本中的字段不用清单中的任何词就是假成功，而这样打印在 `((__aligned__))` 之前的 `__attribute__`，会让 clang 的同名字段在本规则读的文本里变成真正的属性（本规则不报告）。用 `__aligned__` 测量的两种写法关卡都不会通过：gcc 拒绝声明中间的 pragma（`INCONCLUSIVE`），或 CBMC 无法解析那段输出文本；目前不知道任何用清单中的词而能通过的写法

### 记录布局（CBMC）

CBMC 5.95.1 对某些 struct 和 union 的布局与 clang 不同。已测得的例子：`struct { unsigned short kind; union { char name[14]; unsigned int speed; } body; }`（CBMC 为 32 字节，clang 为 20 字节）、`unsigned int` 之前的一串 `unsigned char` 位域（8 与 12 字节）、不带参数的对齐属性和 `_Alignas(类型)`（CBMC 不套用）、在空栈上的 `#pragma pack(pop)`（clang 保留紧缩设置，CBMC 取消），以及 `compile.flags` 中 CBMC 不套用的布局选项（`-fpack-struct`、`-fshort-enums`、`-mms-bitfields`）。依赖这类类型的 `sizeof`、`offsetof` 或 `_Alignof` 的代码，会按编译后的程序所没有的布局被检查。

verify 运行之后，关卡对每个可编辑源文件用 clang 编译该单元（compile 关卡的选项，再加 `-g -gdwarf-5 -gno-split-dwarf -fno-debug-types-section -fstandalone-debug -fno-eliminate-unused-debug-types -fno-lto -fembed-bitcode=off`），并用 `llvm-dwarfdump --debug-info` 从目标文件的调试信息读出每个 struct 和 union；同时从预处理单元的 `cbmc --show-symbol-table` 读出同样的记录。在项目文件中声明的每个记录都必须被两个工具列出，且种类（struct 或 union）、成员名称、大小、成员偏移、成员大小、数组元素大小和位域位置相同。两个工具对某个标签各只列出一个记录时，这两个记录只按标签配对，不论声明在哪里。

一个单元内同一标签有多个记录时（块作用域），每个记录按其定义所在的行配对；若该行上同标签的记录不止它一个，它就必须与 CBMC 中该标签的每个记录一致。无名记录按其定义所在的行配对：该行上两个工具各只有一个无名记录时，与该行的 CBMC 记录比较；否则，该行上两个工具各只有一个与它同种类、同成员名称的无名记录时，与那个 CBMC 记录比较。CBMC 把成员相同的无名记录合并为一个记录，位置取第一个的声明处，因此所在的行无法决定比较对象的无名记录，会与两个工具都列出的 typedef 名称所指的记录比较；没有这种名称时，若它是另一个记录的按值成员，则视为已比较（那个记录的比较涵盖它的成员）；否则它必须与 CBMC 中同种类、同成员名称的每个无名记录一致。这种配对只有在调试信息列出单元定义的每个记录时才可靠，而实际并非如此：clang 不为定义在表达式内（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、类型转换、复合字面量）、参数列表内，或它不生成代码的函数（单元从未调用的 `static` 或 `inline` 函数）内的记录写调试条目；记录位于表达式或类型转换内、或位于只在死代码中被调用（`if (0) helper();`）的 `static` 函数内时，CBMC 会列出它，于是同标签的另一个记录、或同一行上成员名称相同的另一个记录，会被拿来代替它比较。

因此关卡用 clang 再编译该单元一次，选项相同、另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`，打印 clang 完成定义的每个记录，并要求该清单与第一次编译的调试信息一对一列出相同的记录。清单出自独立的一次编译，是因为这两个选项会改变 clang 编译出的布局：带上它们，clang 在右大括号处就为记录布局，写在大括号之后的属性尚未生效（已测得：`struct { char c; int i; } __attribute__((packed))` 不带这两个选项为 5 字节，带上为 8 字节），所以清单只读名称、种类与行号，不读大小。

对齐用探针结构（`struct { char lead; T member; }`）比较：在 `#pragma pack()` 之后把它们附加到两个工具的预处理文本末尾；项目文件在文件作用域声明的每个 struct、union、enum 标签和每个完整对象类型的 typedef 各有一个，名称出现在项目文本中的每个系统 struct 或 union 也各有一个。两个工具都列出的系统记录同样比较；只有一个工具列出的系统记录则忽略（clang 与 CBMC 读取的编译器自带头文件不同：`<stdatomic.h>` 只对 clang 声明 `struct atomic_flag`）。系统类型只有在项目文本写出其名称时才有对齐探针：`<pthread.h>` 的 `__pthread_unwind_buf_t` 在 clang 中对齐为 16、在 CBMC 中为 8，因此写出该名称的程序为 `ERROR`，只包含 `<pthread.h>` 的程序则不是。

每个差异都是一条 `record-layout` 诊断。这个步骤只会拿掉“通过”：关卡原本会通过时改为 `ERROR`（`TOOL_ERROR`），摘要即布局问题。同一次运行中 CBMC 找到的反例照常报告（`COUNTEREXAMPLE_FOUND`），因其他原因为 `INCONCLUSIVE` 的运行仍为 `INCONCLUSIVE`；此时布局问题记在 `details["record_layout_problem"]`、一条备注以及（有差异时）诊断中。布局有差异时，CBMC 是按它自己的布局算出该反例的，编译出的程序中未必会发生，与没有本步骤时相同。同样以 `ERROR` 取代通过：

- clang 的记录布局清单与其调试信息列出的记录不相同的单元（定义在表达式内的 struct 或 union：`sizeof(struct { int a; char b; })`、`offsetof(struct { char c; long d; }, d)`、`&(struct { int x; int y; }){1, 2}`，或编译期断言宏的 `sizeof(struct { int : -!!(e); })`；
  - 定义在参数列表内的；
  - 定义在单元从未调用的 `static` 或 `inline` 函数内的，例如函数体含有 `union { float f; unsigned u; } pun;` 而未被使用的 `static inline` 辅助函数；
  - 系统头文件也算：clang 的 intrinsics 头文件在 `static inline` 辅助函数内定义 `struct __loadu_pd` 这类记录，因此包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的单元无法通过（已测得：调用 `_mm_add_epi32` 的单元没有本步骤时通过关卡，有本步骤时为 `ERROR`），而包含 `<immintrin.h>` 的单元虽有同样的记录，有无本步骤都是 `INCONCLUSIVE`，因为 CBMC 把该头文件的辅助函数所调用的 `__builtin_ia32_*` 函数报告为未声明；
  - 测过的 35 个 C 与 POSIX 头文件没有这种记录；
  - clang 的清单不说明某个记录为何没有调试条目，所以关卡无法把这些诚实的情况与 CBMC 会列出的情况分开；
  - 对别处定义的记录使用复合字面量或类型转换不受影响；
  - 还有 `-fblocks` 下的块指针类型，clang 会为它列出自己生成的描述记录；这种程序原本就是 `INCONCLUSIVE`（关卡为检查隐式 `int` 而运行的 `gcc -fsyntax-only` 不接受块语法，给出 `implicit-int-unchecked` 诊断），现在仍是 `INCONCLUSIVE`）、
- 列出记录的那次编译失败而普通编译成功的单元（常量表达式依赖写在右大括号之后的属性：`struct wire { char kind; int length; } __attribute__((packed)); _Static_assert(sizeof(struct wire) == 5, "");` 在列出记录的编译中失败，因为该记录在那里是 8 字节；把属性写在标签之前（`struct __attribute__((packed)) wire { ... }`）或使用 `#pragma pack` 则没有这个影响）、
- 预处理后的文本写出 `__va_list_tag` 或 `__NSConstantString_tag` 的单元（这是 clang 自己声明的两个记录的标签；清单无法分辨程序以这种标签定义的记录与 clang 自己的记录，没有这条拒绝时，类型转换内这样的记录会通过关卡；`<stdarg.h>` 与 `va_list` 不会写出这两个标签）、
- 只有一个工具列出的项目记录（未使用的局部 struct、无名 struct 类型的未使用静态对象）、
- 本步骤无法归属到单一 CBMC 记录的记录（一个单元内同一标签有两个记录，而其中一个的标签写在关键字的下一行：CBMC 报告关键字所在的行，clang 报告标签所在的行；没有 typedef 名称、也不是按值成员的无名记录，它与另一个同种类、同成员名称的无名记录同在一行，或该行没有这样的 CBMC 记录，而且有另一种布局的无名记录与它成员名称相同：例如在一张 `double value` 的查找表旁边的第三张 `static const struct { const char *name; int value; } t[]`，或 `<stdlib.h>` 之后的 `struct { int quot; int rem; }`，因为 `div_t` 和 `ldiv_t` 的成员名称相同，或宏在同一行为几个大小不同的类型 `T` 展开出的 `static struct { T value; int set; } name;`）、
- 项目文件中探针无法拼写的类型名称（含有字母、数字、下划线以外的字符：`w$cell`）或 CBMC 所分析的文本中没有的类型名称、
- 调试信息中的 `_Atomic` struct、union 或复数类型（作为成员、typedef、程序使用的对象或指针目标：clang 会把这类类型填充并对齐到无锁大小，3 字节的 struct 变成 4 字节，CBMC 不会，而调试信息不记载填充后的大小；两个工具布局相同的 `_Atomic struct { int a; }` 同样被拒绝）、
- `compile.flags` 中的 `-emit-llvm`（目标文件成为没有调试信息节的 LLVM bitcode；`-flto` 和 `-fembed-bitcode` 只在这次编译中被关闭）、
- 会改写调试信息中名称的 `compile.flags`（`-fdebug-prefix-map=`、`-ffile-prefix-map=`、`-fdebug-compilation-dir=`、`-ffile-compilation-dir=`、`-gcodeview`）、
- clang 预处理文本中不符合「行号、可选的双引号文件名（不含控制字符，转义只能是 `\\` 和 `\"`）、标志数字」形状的行标记、
- 本步骤无法归属的调试信息（编译目录不是本次运行的快照、单元以另一个文件命名、记录位于没有任何行标记提到的文件、编译预处理文本所得的记录与编译源文件所得的不同、读取器无法完整读懂的输出或布局清单（记录清单在某个条目中间结束，或缺少 clang 在每个 x86-64 单元中自己声明的两个记录之一）、目标文件不是 64 位 x86-64 ELF（`llvm-dwarfdump` 必须打印出 `file format elf64-x86-64` 与 8 字节的地址；`-m32` 与 `-m16` 产生 `elf32-i386`，而 CBMC 以 64 位目标建模；这项判断不使用记录清单，因为源代码中的字符串可以在清单里多写出一个条目）、没有目标文件）、
- CBMC 在探针文本上运行失败（例如项目文本写出只有 clang 的头文件才补全的类型），
- 以及缺少 `llvm-dwarfdump`、其 LLVM 主版本与 clang 不同或读不出 clang 的版本（用 `LEANC_LLVM_DWARFDUMP` 指定该程序）。

本步骤的某次工具运行超过关卡的时间限制时，以 `TIMEOUT`（而不是 `ERROR`）取代通过。本步骤不比较：harness 单元；对变量要求的对齐（对象的 `__alignof__`）；块作用域记录以及没有 typedef 名称的无名记录的对齐（其大小与成员会比较）；在项目文件中没有文件作用域名称的类型（`va_list`、向量类型，以及只出现在表达式内、只出现在程序仅测量其大小的对象中、或只作为单元声明但从未定义的函数的返回类型（`sizeof(mk())`）的 `_Atomic` struct 类型）；被某个 `compile.flags` 条目改变大小、且没有任何被比较的记录或 typedef 带有的类型（这样的条目由 `compile.flags` 检查拒绝）；受保护头文件只对 CBMC 声明、且与另一个记录同在一行的记录（配对假设两个工具读到相同的声明；[上面的程序文本比较](gate-cbmc.zh-Hans.md#程序文本cbmc)会拒绝这样的单元）；大小、偏移和对齐以外的任何差异。凡是程序文本写出这些类型的大小或对齐之处，由[下一行](#大小常量cbmc)比较。`wp` 和 `lean` 关卡没有这项检查，且这项比较只在 Linux x86-64 上测量过

### 大小常量（CBMC）

关卡原本会通过时，比较每个可编辑源文件与 harness 中，项目文件各行上每个 `sizeof`、`_Alignof`、`__alignof__` 与 `offsetof` 的值；`inductive` 关卡在编译任何内容之前对其 harness 做同样的比较。clang 从它读到的文本（见上面的“[程序文本](gate-cbmc.zh-Hans.md#程序文本cbmc)”）计算这些值；接着 clang 与 CBMC 都必须接受各自文本的一份副本，其中每个这样的表达式都与它的值核对，CBMC 拿到的是 verify 运行所读的文本。CBMC 算出不同的常量时为 `ERROR`（`TOOL_ERROR`，`constant-agreement` 诊断），消息写出该表达式、所在行与两个值：`sizeof(va_list)` 在 clang 中为 24、在 CBMC 中为 8。即使该值没有害处，程序仍被拒绝。

除 `sizeof(va_list)` 外已测得：向量类型的 `_Alignof`、clang 会填充的 `_Atomic` struct 的 `sizeof`、操作数为 `char` 或 `short` 的 `sizeof(c ? a : b)`、函数的 `sizeof` 或 `__alignof__`、packed 成员或 CBMC 不套用其对齐属性之变量的 `__alignof__`。同为 `ERROR`：clang 算不出常量的表达式（harness 中变长数组的大小，或 harness 中 `n` 为变量的 `offsetof(struct m, d[n])`）、只有 clang 能折叠其下标的 `offsetof`（`const` 变量），以及含有这类表达式的单元中以 `leanc_constant` 开头的项目名称、或定义了枚举常量的 `assert` 条件（glibc 把条件写两次）。

可编辑源文件中下标为变量的 `offsetof` 不在此比较，列在 `details.constants`；其类型已由记录布局步骤（[上一行](#记录布局cbmc)）比较。出于其他原因的判定（反例、无法下结论的原因）都不经过本步骤，没有写出这类表达式的单元不需要额外运行。不比较：没有以这些词写出的大小（`va_list` 数组两个元素之间的距离：这样的程序仍可能是 `VERIFIED_BOUNDED`）、系统头文件各行上的表达式，以及位于 CBMC 忽略之处的表达式，例如成员、typedef 或变量上的 `aligned(...)` 参数或 `_Generic` 未选中的分支

## 类型与转换

### 枚举、位域、union（CBMC）

CBMC 5.95.1 把每个枚举操作数都当作 `int` 计算；没有负的枚举常量时，clang 与 gcc 使用 `unsigned int`。因此对第一个枚举常量，`mode - 1 >= 0` 在构建中为真，在 CBMC 中原本为假。如果一个枚举常量排在放不进 `int` 的枚举常量之后，CBMC 给它的类型也与 clang 不同（`enum { ALL = 0xFFFFFFFF, FIRST = 1 }`：`0 - FIRST < 0` 在 CBMC 中原本为假）。向位域赋值（`=`、`+=`、`++s.b` 等）这个表达式的值，在 CBMC 中是声明的类型，在构建中是按宽度提升后的类型：`unsigned level : 3` 时 `(s.level = x) - 3 < 0` 在 CBMC 中原本为假。

Lean C 读取 clang 对每个单元（可编辑源文件、harness、inductive harness）文本的语法树，在每个枚举操作数、这类枚举常量的每次使用和位域的每个这种值外加上到构建所用整数类型的转换。CBMC 读取转换后的副本（`build/cbmc/verify_converted/`、`build/cbmc/vacuity_converted/`）。用 clang 未优化的代码做两次比较来检查副本：它必须与原文本产生相同的代码；把每个枚举类型都改为有符号后，代码也必须相同。无法证明时关卡不能通过（`ERROR` 并带 `operand-types` 诊断，指明被拒绝代码的文件与行，或代码不同的函数；或 `TIMEOUT`）；反例仍会报告，并同时指出这个问题，因为编译出的程序可能没有该反例。记录布局、这类操作数、`compile.flags` 条目与大小常量同时使一次运行不能通过时，摘要会逐一列出。

以下情况会被拒绝：

- 枚举类型有一个 `int` 与 `unsigned int` 都放不下的枚举常量；
- 枚举类型写明了底层类型（`enum e : unsigned`）；
- 两个同名（tag 相同）的枚举类型符号或大小不同；
- `-fshort-enums` 且使用了任何枚举类型；
- 符号会影响结果的枚举操作数出现在 `typeof`、`_Generic`、数组大小、内建函数或内联汇编中（请在该处转换为 `unsigned int`）；
- 枚举类型、带位域的 struct 或 union，定义在类型转换、`sizeof`、复合字面量或参数列表之内，例如 `(enum { OFF, ON })x`（请先单独定义该类型）；
- 转换为含有数组或指针的 union，例如 `(union message)text`（请写成 `(union message){.text = text}`）；
- 含有数组或指针的 union 中，指定了对齐而大小不是该对齐倍数的成员，与更长的成员写在同一个声明中的指针，以及该 union 为 packed 时本身是位域的成员（请把位域放进一个 `struct`；其他情况请让每个成员各有自己的声明）；
- 对 `register` 枚举对象或与 `int` 等宽的枚举位域使用 `<<=`、`>>=`，或使用以其他宽度计算的复合赋值，例如 `+= 1L`（请写 `x = x >> 1`）；
- 排在放不进 `int` 的枚举常量之后的枚举常量被用作数组大小或指定初始化的下标，或它的名称还指别的东西（请先声明放得进 `int` 的枚举常量）；
- 可变长度数组的大小中的转换、调用、赋值或复合字面量（请先在变量中算出大小）；
- 对位域使用 CBMC 以声明类型计算的复合赋值，而这可能存入别的值或隐藏 `int` 的溢出（`s.level /= n`、`int n` 时的 `s.level += n`、31 位位域的 `+= 1`；请写 `s.level = s.level + n`；小字面量、`c == 'x'` 这类比较、较小的无符号操作数、`|=`、`&=`、`^=` 可以使用）；
- 位域的名称出现在 `typeof`、数组大小或 `offsetof` 中（整个操作数就是一个成员的 `typeof`，例如 `typeof(p->len)`，可以使用，因为 clang 对位域会拒绝它）；
- union 与其他值共用大括号的初始值（`union { unsigned char b[4]; unsigned all; } u = {1, 9}` 在 CBMC 中让 `u.b[1]` 为零；`{0}`、`{{1, 9}}`、`{.all = 9}` 与 `.u.all = 9` 可以使用，但该列表不得对同一元素指定两次），后面的值可能取代字符串一部分的初始值（对整个字符串、指针或数值指定两次可以使用），或没有指定符的字符串紧跟在指定的字符之后的初始值（`{.tag[1] = 'x', "ab"}`：clang 把 `"ab"` 存入 `tag`，CBMC 存入下一个成员）；
- 以及 clang 无法编译的文本。

可选检查看到的是构建的运算：`mode` 可以为 0 时 `unsigned-overflow` 会报告 `mode - 1`，`a` 可以小于 `b` 时会报告 `a - b`；`conversion` 会报告 `flags & ~FLAG`，因为 `~FLAG` 是负数；这与 `unsigned int` 操作数的情况相同。请写 `(int)mode - 1`、`(int)a - (int)b` 和 `flags & ~(unsigned)FLAG`。同一步骤还会写明初始化 `_Bool` 位域的值的转换：CBMC 只保留该值的最低位，因此 `struct view v = {data, n, data};`（其中 `bool present : 1`）曾使 `present` 为假。对这类位域使用复合赋值会被拒绝，除非其值始终为 0 或 1：`v.seen |= i == 0` 可以接受，`v.seen |= flags & 4` 请写成 `v.seen = v.seen | (flags & 4)`。

对含有数组、或含有不同类型指针的 `union`，CBMC 原本读到错误的值：在 CBMC 知道 `i` 时，`frame.words[i] ^= key` 对 `frame.bytes[0]` 改动两次；`message.header.kind = kind` 之后 `message.raw[0]` 仍是旧值（超过 64 个元素的数组）；对 `union { const struct unary *unary; const struct binary *binary; } as;`，经由 `node->as.binary` 的写入会丢失，递归函数会读到最内层调用的指针。副本把这种 union 的每个成员各放进一个 `union`，CBMC 于是读取整个对象。若一个会调用自身的函数还取用自己的、含有这种 `union` 的对象的地址，由 `malloc` 内存块组成的树可能需要数分钟；请让每个节点一开始就清零（`calloc`、`= {0}`）

### 溢出检查、浮点转换、旧式调用、地址（CBMC）

[上一行](#枚举位域unioncbmc)的步骤在同一棵语法树中读取这些内容。`__builtin_add_overflow`、`__builtin_sub_overflow` 与 `__builtin_mul_overflow`：CBMC 5.95.1 先把两个操作数转换为结果类型再计算，构建则用精确值计算（结果为 `uint8_t` 时，300 + 0 只在构建中溢出）。结果类型放得下两个操作数的所有值时接受该调用（`__builtin_mul_overflow(count, sizeof(int), &size)`、`__builtin_add_overflow(size, 16, &size)`）；否则请先检查操作数的范围再转换，或使用更宽的结果。转换为整数类型的浮点值：NaN 或超出该类型范围的值是未定义行为，而 CBMC 会算出某个数且不报告，所以 `if (x < 0 || x >= 4) return 0; return table[(int)x];` 曾得到 `VERIFIED_BOUNDED`，尽管 NaN 会到达该表。

现在每个可编辑源文件、头文件与 harness 中的这类转换都会检查，不需要在规格中要求，错误的转换是反例（`arithmetic overflow on float to integer type conversion`）；存入位域的值必须放得进它的宽度（5 位的 `pixel.red = share * 32.0f` 在 `share` 为 1 时放不进：C 未定义，clang 存入 0，gcc 优化后的代码可能继续用 32；要保留低位请写 `(unsigned)(share * 32.0f)`）。无法检查因而拒绝的有：`x` 为浮点数、目标是 `_Bool` 或枚举或不能读取两次的 `n += x`（`*p++ += x`；请写 `n = n + x`），以及值放不进该类型、或 Lean C 不计算的常量（例如静态初始值或枚举常量）：它只读取数字、枚举常量与 `+ - * /`，所以 `(int)(RATE * 0.02)` 可以接受，`(int)(sizeof(int) * 1.5)` 则拒绝（请直接写出数字）。

经由没有形参的声明、带实参的调用（`int above(); ... above(level)`、`int (*test)()`，或对以旧式写法 `int above(x) double x; { ... }` 定义的函数写 `(*above)(level)`）：构建原样传递 `int`，CBMC 则把它转换为形参的类型。除非同一文件以与实参完全相同的类型定义该函数，否则拒绝；请为函数或指针的声明写上形参类型。带 `_Bool` 或 `float` 形参的旧式定义在函数之内才缩小实参（300 作为 `_Bool` 变成 0，CBMC 则得到 1），所以除非实参已是该类型，这样的调用也会被拒绝。由其他类型的指针（例如对 `int narrow(unsigned char)` 写 `(int (*)(int))narrow`，或由 `void *`）得到的函数指针会被拒绝：除非类型相同，否则经由它的调用是未定义行为，而 CBMC 接受类型相近的函数。

指向存放函数指针的表或 struct 的指针会被接受。类型以 `typeof` 写出的指针（`__typeof__(x) *p = malloc(n)`）在转换时被拒绝，因为 Lean C 无法判断它是否指向函数。把地址当作数使用（`(uintptr_t)p & 3`）：CBMC 给每个对象一个对所有类型都对齐的地址，因此处理未对齐起点的代码永远不会到达。在可编辑源文件、其头文件与 harness 中都拒绝，假设（`LEANC_ASSUME(((uintptr_t)p & 7) == 0)`）与成员的偏移（`(size_t)&((struct s *)0)->m`）除外；对齐检查、地址的哈希，以及把两个地址当作数字比较的 `memmove` 也因此被拒绝。请只比较或相减指向同一对象的指针；要判断两个缓冲区是否重叠，请在其中一个上循环并用 `==` 比较（两个对象之间的 `<` 未定义，会成为反例）；或对齐缓冲区中的偏移，并在 harness 中假设该缓冲区的对齐。

拒绝时为 `ERROR`，`operand-types` 诊断给出文件与行；反例仍会报告。项目之外的头文件中没有任何代码会执行的 `static` 函数不会导致拒绝。通过 union 把地址当作数读取（存入的是 `value.text`，读取的是 `value.number`；CBMC 取对象内的位置，常为 0，编译结果取地址）没有被证明不存在：判定列出每个与指针共用字节而被读取的数，并且在通过之前由 CBMC 寻找会在那里读到地址的输入，再由原生重放执行。检测不到：通过 `memcpy` 读取的地址、以同样方式读取的 NaN 的位（CBMC 给计算出的 NaN 的位与 CPU 不同）、两个字符串字面量之间的 `==`

## 数组、对象与指针

### 长度未知的数组、初始值（CBMC）

CBMC 5.95.1 按读到代码时的声明保留数组。头文件中有 `extern uint32_t slots[];`，其下有内联函数，而 `uint32_t slots[4];` 在包含它的源文件中时，以计算出的索引写入的值会丢失，越过末尾的访问也不报告（`VERIFIED_BOUNDED`）。两个 CBMC 关卡现在把长度写入每个这样的声明，数组由另一个文件定义时也一样。用类型名称代替方括号的声明，或者程序使用了某个数组的元素、而没有任何被检查的文件给出它的长度（只由测试 driver 定义的表格；只有可编辑文件声明的长度不算）时，关卡为 `UNKNOWN`，指出文件与行号，并且不运行 CBMC（因此也不报告反例）：请在头文件中写出长度，或在 harness 中定义该数组。两个文件（包括 harness）为同一数组声明不同的长度时也一样；测试 driver 的对象，其 struct 只由可编辑文件写出时也一样。

只比较地址是可以的。harness 中的可变长度数组可以有一个可变长度，即第一个（`char text[length][8];`），关卡会检查它是正数（不检查编译后程序的栈是否容得下）。其他大小可变的类型以及这种数组的 `sizeof` 为 `UNKNOWN`：请使用保存长度的变量、常量长度或 `malloc`。对浮点数做除法的长度或指定初始化下标（`char text[(int)(a / b) + 1]`）也是 `UNKNOWN`，因为 CBMC 在那里可能把商舍入错误：请先在变量中算好。两种静态对象也一样：最后一个成员没有长度却有初始值（`{7, "ok"}`，CBMC 会丢掉），以及初始值取自名称较后的对象的成员或元素（CBMC 按名称顺序设置对象）。

对普通的数（`static int size = rows * columns;`），关卡写出它的值。CBMC 从别处取得的值与类型也是 `UNKNOWN`：超过 1000 个元素的数组没有自己的大括号，而第一个值不是 0（`struct { int cells[1001]; } t = {1};` 之后，每个元素在 CBMC 中都是 1；请写 `{{1}}` 或 `{.cells[0] = 1}`）；先整个给出、后来只取代一部分的值（`{.p = q[0], .p.y = v}`；请在声明之后再给该成员赋值）；以无名位域开头的 union 得到没有成员名称的值（请写 `{.value = 1}`）；可变长度数组与有初始值的变量写在同一个声明中，而 Lean C 无法把声明拆开：在 `for` 的头部中，或名称之前有属性、`typeof` 或类型定义（一般的 `int last = n--, a[n];` 以 `int last = n--; int a[n];` 检查）；改变复合字面量（`(int){n} = 5`，CBMC 改变的是 `n`）；函数外也有 `struct s` 时，函数中的 `struct s;`；以及在参数列表、条件或其他表达式中定义、之后又在同一个函数中使用的 struct、union 或 enum（请在函数之前定义）。

### 跳过声明的跳转、指向多个对象的指针（CBMC）

[同一步骤、同一棵语法树](#枚举位域unioncbmc)。`goto` 或 `case` 标签跳过某个变量的声明，而该变量在标签之后使用（`if (n == 3) goto started; unsigned total = 5; started: return total;`）：CBMC 5.95.1 在那条路径上也让 `total` 等于 5，构建在那里则是任意值。拒绝（`ERROR`，`operand-types`）：请在跳转或 `switch` 之前声明该变量。以 `==` 或 `!=` 比较一个对象的结尾与另一个对象的开头：CBMC 一律认为不相等，编译后的程序却可能得到 `left + 8 == right`；现在在每个可编辑源文件、头文件与 harness 中，CBMC 会探索两种结果，假设以及只由假设调用的 `static` 判断函数除外。

值为任意、只由条件决定指向哪个对象的指针（`struct view v; LEANC_ASSUME(v.cell == first || v.cell == second);`）：CBMC 不知道是哪个对象，并丢弃经由该指针的每次写入，所以错误的代码曾经通过。`cbmc` 关卡（`details.unknown_pointers`）与 `inductive` 关卡（摘要：文件、行号与指针）以 `INCONCLUSIVE` 结束并指出该指针，或得到它的 `memcpy()` 等调用。请改用赋值：`v.cell = nondet_bool() ? first : second;`；直接写 `LEANC_ASSUME(v.cell == first)` 也可以。有假设查看地址时，由整数做出的指针（`(unsigned char *)address`）也一样。

`inductive` 关卡拒绝每个由整数做出的指针，并按“[带契约的循环改变了什么](gate-inductive.zh-Hans.md#带契约的循环改变了什么)”一行所述拒绝写入和重复读取；在某条路径上未赋值的指针（`int *at; if (open(&at) != 0) return -1; *at = 0;`）也算在内：声明时请给一个值，例如 `0`。

### 整个数组与原子内置函数（CBMC）

[同一步骤、同一棵语法树](#枚举位域unioncbmc)。CBMC 5.95.1 以两个名称记录同一个数组变量：整个数组（`&rates`）与它的第一个元素；指针可能是其中任一个时（`rare ? (int *)&rates : &rates[1].id`），它读写了错误的元素。现在每个可编辑的源文件、头文件与 harness 中的 `&rates`，以及数组字面值或字符串前面的 `&`，都以由第一个元素转换而来的指针交给 CBMC。CBMC 仍持有同一个数组的两个名称时（类型没有普通名称的字面值，`&(__typeof__(rates[0])[2]){ ... }`），两个关卡都是 `INCONCLUSIVE`；请把该数组声明为变量，写 `&` 加它的名称。

三种原子内置函数以编译结果的意义写出：结果写到新值或目标所在位置的 `__atomic_exchange`、`float` 与 `double` 的 `__atomic_compare_exchange`（编译结果比较字节，所以 `0.0f` 不等于 `-0.0f`）、有符号数的原子加减（会回绕；规格要求 `conversion` 或 `unsigned-overflow` 检查时除外，CBMC 仍会报告回绕）。原子与溢出内置函数读写的每个指针都必须留在它所指名的成员数组内。`inductive` 关卡拒绝原子内置函数（接受 `__atomic_test_and_set`），以及其 harness 会执行到的内存栅栏与 `__atomic_clear`：该关卡是 `INCONCLUSIVE` 并指出每一处。请不用它来写该访问，把栅栏移到 harness 不会执行到的函数，或不使用该关卡。

### 空指针检查之后的指针（CBMC）

指针可能为 `NULL` 时，CBMC 5.95.1 也会走空指针的路径，而在那里读到的指针（`if (!list || !node) return -1; list->tail->next = node;` 中的 `list->tail`）没有已知的对象。程序中没有任何地方比较两个指针、查看地址或把指针当作别的东西处理时，这没有影响：只有在前一次访问已经检查失败之后，运行才会到达那里。除此之外，[上一行](#跳过声明的跳转指向多个对象的指针cbmc)会拒绝的程序会再验证一次：这次运行在每次经由指针的访问之前，证明该指针不是 `NULL`，并且 CBMC 用的正是它指向的对象和元素。这也包括在记录自带文字或数字的链表、树或哈希表中逐个查找（`while (node && strcmp(node->name, name)) node = node->next;`，`printf("%s\n", node->name)` 亦然），而此前以长度未知的 `memcpy`、`memset` 或 `snprintf` 写入过某条记录：CBMC 还会走最后一条记录之后的各轮，而没有任何运行会到达那里。把指针当作别的东西处理的程序总会有这第二次运行：逐字节复制指针（可处理任何大小项目的排序或交换）、从 union 中 `double` 或整数旁边读取指针、以 `memcmp()` 比较指针、在指针的低位保存标记，或从成员走到包含它的结构体；以 `memcpy()` 或 `memmove()` 把含有指针的记录或数组复制到整个变量或其成员以外的地方时也一样（`memcpy(&table->entries[table->used++], entry, sizeof *entry)`；赋值 `table->entries[table->used++] = *entry;` 不需要第二次运行）。

CBMC 曾保留这种指针的旧位移，把值写进错误的元素（这样排序之后的 `queue[0]->runs++`），或在比较两个指针之处走错分支；第二次运行在每次访问处证明所用的元素。无法证明时（按字节交换、指针指向同一数组的排序），再运行一次，由指针本身决定位置，耗时更长。这类正确的代码大多可以通过。各次运行都无法证明所用的元素时（按字节交换含有指针的记录，又经由类型转换存入成员比指针小的结构体），程序被拒绝。第一次运行的反例若在证明了每个元素的运行中不再出现，拒绝信息会指明它，但不算反例（`UNKNOWN`）；与拒绝一同报告的反例仍可能不是构建的行为。

只写入指针一部分的 `memcpy`、`memmove` 或 `memset`（`memcpy(&to, &from, sizeof *to)`、`memset(&log->last, 0, sizeof *log->last)`）会报告为错误，指针由 `typedef` 或 `__typeof__` 命名、或长度计算的是另一个同名类型时也一样。其他只写入指针一部分的写入，会让 CBMC 继续使用原来的指针或另一个指针：字节数写错的循环、经由 `int`（类型转换，或比旁边的指针小的 union 成员）、经由类型转换存入并在指针中间结束的结构体、`memset((char *)entry + 4, 0, 8)`、`memcpy(entry + 1, bytes, 4)`。

程序文本不能排除这种写入时，CBMC 会多运行一次（`details.raw.parts`），寻找程序在只写入一部分之后读取的指针。找到时关卡不通过：`INCONCLUSIVE`，并指出读取的行号（`details.pointer_parts`），从不作为反例。没有人当作指针读取的部分不成问题：union 中与名称并列的数（由标记说明哪一个有效）、在指针旁边清零的计数器、逐字节完整复制或交换的记录。在这样的程序中仍被拒绝，因为 Lean C 不跟踪该值：写在另一个值的大括号中的记录（`struct pair p = {token, 1};`；请写 `p.token = token;`）、传给 `...` 的记录，或作为调用结果的一部分读取的记录（请先把结果存入变量）。检测不到：由程序计算出的两半，或由调用以数的形式传递的两半拼成的指针，以及只出现在 `inductive` 关卡 harness 中的这种写入。

所有检查都成立时，由第二次运行给出判定（`cbmc` 关卡：`details.raw.pointers`）；有一项失败时，程序不通过验证，并指出行号；这次运行达到 `timeout_s` 或 `memory_mb` 时，关卡会如实说明（`TIMEOUT` 或 `ERROR`；第一次运行已有反例时是一条 note，该反例可能不是构建的行为）：这时还没有对该指针作出判断。第二次运行可能比第一次久得多（向搜索树插入四个键时测得：2 秒与 100 秒），也可能需要更多内存；未到达代码的列表与原生重放使用不含这些检查的程序。`inductive` 关卡还会在循环之前检查其契约所经由的指针。仍然拒绝：

- 只由条件选定的指针（按字节比较也算），
- 在地址可能离开其所命名的位置、因而可能写坏半个链接的程序中这样的查找（程序使用存在内存里、指向结构体内数组的指针，如 `cursor->at[i] = 0`，或把最后一个数组长度为 `[]`、`[0]` 或 `[1]` 的结构体放在其他数据之前；
  - 移动单个成员的地址、把它变成指向另一类型的指针或交给库函数；
  - 把这样的地址存进结构体、数组或静态变量，或交给经由函数指针的调用，同时又移动某个同类型的指针（`ages[n / 2]`）；
  - 经由指针把一种数据当作另一种使用，例如把结构体叠在文本上，或在同一个 union 中放两个不同类型的指针（`const char *` 与 `const struct node *` 也算）；
  - 在同一个 union 中把文本放在指针旁边；
  - 在假设中经由指针写入；
  - 以 packed 压紧含有指针的结构体；
  - 在同一个文件里让结构体与另一个类型同名；
  - 或以 Lean C 不知道会留在原处的其他方式写入，例如把同一个堆块当作两种结构体使用；
  - 任何文件中有一处就足够，信息会指出原因（`details.links_may_be_cut`）；
  - 请在写完旁边的字节之后再设置链接，复制固定数目的字节，或直接以下标访问该数组；
  - 程序自己的函数若只读写该成员，例如 `read_number(text, &c->age)` 中的 `*out = value;`、`memset(&n->count, 0, sizeof n->count)`，以及成员是结构体时的 `memcpy(&n->rec, rec, sizeof *rec)`，都没有问题，但把地址连同长度再交出去的函数不行，例如包着 `memcpy` 的 `fill(&n->count, &five, sizeof five)`），

  其中包括以记录的成员作链接、再以 `offsetof`（`container_of`）走回记录的链表，只要其顺序取决于开放的输入（从不属于任何记录的链接走回去会写坏另一个链接的一半；请以指向记录本身的指针 `struct job *next;` 相连），以及把文本放在记录之后 `p->key = (char *)(p + 1)` 的哈希表（请写成最后一个成员 `char key[];`，或给它自己的块），
- 逐字节复制到没有初始值的变量（`const char *name;`）、再交给 `printf`、`snprintf` 或同类函数使用的指针（请写成 `const char *name = 0;`），
- 分成两个 32 位的一半来复制、而 CBMC 记着错误元素的指针，
- 以及 `inductive` 关卡中，经由复制过、而 CBMC 记着错误位移的指针读取的循环契约。

只经由 `double` 到达某处的指针，CBMC 仍然不认识，因此这样的代码也被拒绝；请把指针当作指针复制，在含有 `double` 的 union 中请把指针声明在它前面。程序在存入指针之前就从 `calloc` 块中读取的指针（在空表中查找），对 CBMC 也是 `NULL`。在大小运行时才知道的块中，这只到程序写入一个不是常量的值为止；程序在同一位置写入第二个值时则完全不成立：这时这样的程序可能以 `UNKNOWN` 结束或耗尽内存；请让 harness 以常量大小调用 `calloc`

### 商、已结束的变量、字符串字面量、成员数组、分离的名称（CBMC）

CBMC 5.95.1 有五个错误会让错误的代码以 `VERIFIED_BOUNDED` 结束，上游修复了其中一部分。(1) 被除数是次正规数、除数在 -0.5 与 0.5 之间的 `float` 或 `double` 除法，舍入错误。代码没有排除这种情况时，关卡加上检查；检查不成立时关卡为 `UNKNOWN`（`details.cbmc_limits` 指出文件与行号），不报告反例。请在除法之前检查被除数或除数。CBMC 在读取程序时就知道的两个数用另一条规则相除，商可能低一个单位（`1.29f / 0.33f`）；现在这样的商以更宽一级的类型计算。

(2) `goto` 离开块之后、没有花括号的分支结束之后，块中的变量与复合字面量仍然存活，指向它们的指针仍然有效；`goto` 向回越过声明之后，`goto` 后面的代码读到另一轮的变量。现在这种使用是反例，代码读到的是自己那一轮的值；块的其余部分每一轮各展开一次，检查时间因此增加；从循环中向回跳出的 `goto` 会把两者的轮数相乘地展开，可能耗尽内存（请改写成一个循环，或在 `verification.unwindset` 中为两个循环之一单独设定上限）。离开 `do` 循环的 `goto` 或 `return` 在后面某一轮必然发生时，先前由循环条件离开的路径曾全部丢失；现在会探索它们。

(3) 写入字符串字面量或具有静态存储期的 `const` 对象不会被报告，程序则会崩溃。这种写入现在是反例，经由去掉 `const` 的类型转换、经由 `strchr` 的结果，以及在 `strcpy` 或 `memcpy` 中写入也一样；没有任何写入经过的 `char *` 指向字面量可以接受。如果字面量传给函数指针、对应的参数不是指向 `const` 的指针，而程序又把会写入的库函数（例如 `strcpy`）当作值使用，关卡为 `UNKNOWN`；请以名称调用该函数。

(4) 从一个成员数组或一行走到下一个的指针（`int *p = &grid.cell[0][0]; p[k] = 0;`）会丢失写入。CBMC 现在先得到算好的地址，给出与构建相同的值，因此以前被它误判的正确结果可以通过；除了访问整个结构体的字节（`(unsigned char *)&header`，结构体由系统头文件声明时也一样），C 标准没有定义这种访问；离开成员的，Lean C 会报告，在同一表格内继续的则不会（见“[CBMC 漏掉的检查](gate-cbmc.zh-Hans.md#cbmc-漏掉的检查)”一行）。结构体表格的检查时间可能增加到三倍。从一个成员中间开始、越过它的结尾的写入（`*(struct pair *)((char *)&message + 4) = pair;`）会丢失前一部分，把较短的结构体写到较长结构体的开头则让其余成员变成任意值。

在长度运行时才知道的堆块或数组中，只覆盖位域一部分的写入（`((unsigned char *)entries)[5] = byte;`）会存入错误的位；这种程序的堆块现在由字节组成。CBMC 这样丢失写入的字节时，`cbmc` 关卡以精确计算该写入的方式把程序再验证一次（note 指出行号；只有写入精确的运行才算数，[上一行](#空指针检查之后的指针cbmc)另加的运行也一样），`inductive` 关卡再构建一次；在那里，覆盖两个成员各一部分的 assigns 项仍为 `INCONCLUSIVE`：请写出各个成员。

(5) 一个名称由一个文件私有（`static`、它用到的 `typedef`、带函数体的 `extern inline`）、又由另外两个文件共享时，CBMC 给这两个文件各自的对象。Lean C 让 CBMC 在读过另一个文件之后才读含私有名称的文件，对象就保持完整；几个文件的私有名称互相形成环，或归纳 harness 自己有这样的私有名称时，关卡停止（`ERROR`；`cbmc` 关卡附诊断 `private-name-splits-shared-one`）：请给私有的那个改名。Lean C 的库文本最先读入，因此 `cbmc` 关卡也拒绝以 `leanc_` 开头、由两个文件共享的名称（`shared-name-of-lean-c`）。CBMC 还会合并 C 不允许不同的声明，因此一个文件以不同于定义的类型声明函数或对象（`incompatible-declarations`：为返回 `unsigned char` 的函数写 `bool is_set(unsigned)`；CBMC 会转换返回值，机器代码不会；或为旧式定义 `int is_full(area) float area;` 写 `int is_full(float)`，而该定义收到的是 `double`：请以原型写出定义），或对象在定义处是 `const` 而声明没有写 `const`（`const-object-declared-without-const`）时，关卡不会通过（`ERROR`）；请让这些文件包含同一个写有该声明的头文件。

同样以 `operand-types` 拒绝并指出文件与行号：函数之外、常量对象背后可以改变的复合字面量（`static struct s *const p = &(struct s){1};`：写入之后 clang 仍读到第一个值；请给对象一个名称，或把字面量设为 `const`；`wp` 关卡为 `INCONCLUSIVE`）、保留指向返回的结构体中数组的指针（`int *p = make(k).text;`；请先把结构体存入变量）、任何计算的 `goto`（请改用 `switch`）、语句表达式内向回的 `goto`、循环条件或步进中的 `break` 或 `continue`（`while (({ if (busy) break; n > 0; }))`：构建离开的是这个循环，CBMC 离开的是外层循环）、在条件中保留复合字面量的赋值、向量除法、`*p++ /= y`，以及指向以 `__typeof__` 写出元素类型的静态数组的指针（clang 的语法树不说明它是否为 `const`；请写出类型名称）。未检测：写入自动存储期的 `const` 对象或另一个对象的 `const` 成员、自行改变的 `volatile` 对象

## 值、调用与顺序

### CBMC 编造的值、C 中并不存在的溢出（CBMC）

CBMC 5.95.1 无法计算某个表达式时会改用任意值，只输出一条警告。正确的程序可能因此被否定，没有任何执行能通过的 harness 也可能看似到达。作出判定的运行或 vacuity 运行中有这样的值时，`cbmc` 与 `inductive` 关卡以 `UNKNOWN` 结束：既不报告成功，也不报告反例，`details["arbitrary_values"]` 指出该表达式，CBMC 有提供时也指出文件与行号。Lean C 会写出造成此问题的转换：当作浮点数使用的 `bool` 或枚举位域（`s.valid * 0.5f`）、以浮点数初始化的位域（`{.percent = share * 100.0}`），以及 `s.percent += share`。

CBMC 也无法读取大小不是常量的堆块中只有一个字节、含位域的 struct（`uint8_t alive : 1, age : 7;`）；此时 `cbmc` 关卡为每个出现的大小各用一个块验证程序，最多 125 字节。更长的块以及 `inductive` 关卡，请让 harness 给该块常量大小。有两种 `signed-overflow` 报告是错的，现在按 C 的定义读取：两个指针相减结果为负的 `to - from`（指向两个对象的指针仍会报告），以及 `char`、`signed char` 或 `short` 在极限值上的 `mark++` 或 `--mark`，C 以 `int` 计算后再转换回来（类别 `conversion` 仍会报告）。

### 函数表的调用、参数、重复的访问、递归（CBMC）

CBMC 5.95.1 的另外四个错误。(1) 经由函数指针的常量表格或 struct 调用时，若其中除了 `NULL` 只有一个函数，它会改成直接调用：缺少的项（`handlers[code](x)` 的该项为 `NULL`）、超出表格的索引，以及索引中的每个错误（`handlers[total / parts](x)`）都曾通过；表格中的指针所指的 struct 有一个不是常量时，还可能运行与编译出的程序不同的函数。现在先把指针读入变量，所以这些都是反例；不会失去检查的调用保持原样，例如经由在同一文件中初始化、且列出两个函数的表格。

(2) 它不结束任何参数：指向参数的指针，或指向按值传递的结构中数组的指针（`return person.name;`），在返回之后仍然有效。取得这种地址的函数现在使用一份随调用结束的副本；每次这样的调用占用 CBMC 256 个可取址对象中的一个，有数百次调用的程序可能需要更大的 `verification.object_bits`。若 `...` 之前的最后一个参数既是 `va_start` 的实参又被取址，该单元被拒绝；请自己先把它复制到变量。

(3) 在块内检查过的访问，在块结束之后不再检查；凡指针可能指向内层块的变量或字面值，各次运行传入 `--retain-trivial-checks`，保留每一项检查。(4) 会调用自己的函数中，一个表达式里的两次调用（`n < 2 ? n : fib(n - 1) + fib(n - 2)`、树的总和或高度），若表达式位于 `?:`、`&&` 或 `||` 的分支、没有花括号的语句，或在跳转之后，会失去第一个结果，正确的程序因此被反驳；现在这些部分各自放在一个块中。被 `goto` 或后面的 `case` 跳过声明的变量也会这样失去它的值，而且错误的程序可能通过：若它在两个分支之一中被改变，另一个分支的值就代表两者。

现在它声明在所在块的开头。做不到时（跳入该块、类型在跳转之后才声明、超过 64 个元素且有初始值的数组），若该变量会被改变，该单元被拒绝：请在跳转之前声明它。仍会被反驳的：保留复合字面量地址的分支，或被跳过的这种语句；请让该字面量成为一个变量

### 求值顺序（CBMC）

C 没有规定运算符的操作数、调用的实参、赋值的两边以及初始化列表各个值的求值顺序。CBMC 5.95.1 在表达式里所有的调用、自增自减和赋值之后才读取普通操作数，clang 由左到右，gcc 从最后一个实参开始：对 `x + next(&x)`，CBMC 加的是改变后的 `x`，clang 加的是原来的 `x`，因此以这种方式计算的下标曾得到 `VERIFIED_BOUNDED`，编译出的程序却越界读取。`cbmc` 关卡读取可编辑源文件与 harness 的 clang 语法树（`inductive` 关卡读取它自己的 harness），追踪其中有函数体的每个被调用函数；这种表达式的一部分改变另一部分所读取或改变的内容时，关卡以 `UNKNOWN` 结束。如果只是由指针或下标指出的两个位置可能相同（`b->bytes[b->used++] = data[i]`、`*out->at++ = *in->at++`），这两个关卡改为在表达式之前加入检查：CBMC 对每次执行证明被改变的位置与被使用的位置没有共同的字节，因此任何顺序的结果都相同；有共同字节的执行使关卡以 `UNKNOWN` 结束。

可能不执行的部分（`i < n ? data[i] : 0`）与被调用函数使用的内存以整个对象比较。改变自己所初始化对象的初始值也会被拒绝（`struct window w = {.skip = 0, .n = trim(&w)};`），在这两个关卡中，读取同一个赋值已经取代的成员的结构体字面量也一样（`s = (struct pair){s.b, s.a};`：CBMC 先存入第一个成员才读取第二个值；请先把字面量存入另一个变量；`*out = (struct pair){in->a, in->b};` 会加入上述检查，只有 `in` 就是 `out` 时才以 `UNKNOWN` 结束）。摘要指出文件、行号与互相冲突的内容，`details.evaluation_order` 指出文件与行号，受保护头文件与 harness 中的也一样；反例照常报告。请先用单独的语句算出其中一部分，例如调用的返回值。

调用其中没有函数体的函数视为改变所有内存（`nondet_*`、`strlen`、`abs`、字符函数等少数除外；程序用到 `errno` 时 `malloc`、`strtol` 与打印函数会改变它，`printf`、`puts`、`putchar`、`fprintf`、`fputs`、`fputc` 与 `putc` 不改变其他东西，`free` 改变所给的块，`memcpy` 与 `strcpy` 只改变第一个实参所指的内容，`strtol` 此外只改变所给的结尾指针），通过指针的调用可能到达程序取过地址的每个函数，被调用函数通过参数所做的改变视为改变它收到的整个对象，成员只与同一指针之后或同一变量之中的其他成员不经检查就算分开，由某个成员加偏移量到达的位置（`(&p->x)[1]`、`*(p->item + i)`）除外：使用局部下标与指针的 `a[i++] = b[j++]`、`*p++ = *q++`，`s->item[s->top++] = v`、使用常量表的 `s->data[s->len++] = hex[v]`、从不取地址的 `static` 计数器、两个只读取的调用，以及用在两个变量上的 `push(&s, v) == model_push(&m, v)` 都不经检查就通过。

`next(r) | next(r) << 8` 会被拒绝，位置无法在表达式执行之前指出的表达式也一样：被调用函数经由它自己移动的指针或参数、或在另一个指针之后找到的指针到达的内存，以及通过函数指针调用的函数从实参读出的指针（对 `s->data[s->len++] = next(r)`，`next` 返回 `r->text[r->at++]` 时加入检查，返回 `*r->at++` 时拒绝）、位域、`volatile` 对象、枚举类型的下标。复合赋值（`sum += next(&sum)`）可以接受，因为 CBMC、clang 与 gcc 都最后才读取它的目标。没有可读的语法树时关卡不会通过（`TOOL_ERROR` 或 `TIMEOUT`）
