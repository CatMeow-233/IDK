# `integrity`（完整性）关卡

[README](../README.zh-Hans.md) · [English](gate-integrity.md) · **简体中文** · [繁體中文](gate-integrity.zh-Hant.md)

`integrity` 关卡在其他工具运行或判定可编辑代码之前先读取它。它拒绝会让后面的检查看到“另一个程序”的代码：取代库函数、调用不允许的函数，以及各工具读法不同的 C 写法。本页逐条说明规则、违反时看到什么，以及应该改写成什么。

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](limitations.zh-Hans.md)中。它们都不会把失败变成成功。

每一节原本是同一张表格中的一行，所以文中把各节称为“行”；链接指出所指的是哪一节。

目录：

- [其他关卡何时运行](#其他关卡何时运行)
  - [完整性未通过](#完整性未通过)
- [代码的写法](#代码的写法)
  - [栈帧大小](#栈帧大小)
  - [三字符序列](#三字符序列)
  - [类型选择与隐藏调用](#类型选择与隐藏调用)
  - [两个前端读法不同的词](#两个前端读法不同的词)
  - [预定义宏](#预定义宏)
- [函数与对象的名称](#函数与对象的名称)
  - [外部符号（C）](#外部符号c)
  - [库函数（C）](#库函数c)
  - [驱动程序的定义（C，Linux）](#驱动程序的定义clinux)
  - [对象或函数的第二个名称](#对象或函数的第二个名称)
- [文件与编译器选项](#文件与编译器选项)
  - [快照时间](#快照时间)
  - [只读已批准文件](#只读已批准文件)
  - [`compile.flags`](#compileflags)

## 其他关卡何时运行

### 完整性未通过

`sanitizer`、`cbmc`、`inductive`、`wp`、`lean` 只在完整性关卡通过后运行，否则为 `SKIPPED`（报告原文：“never executed, model-checked or proved”）；`gates` 不含 `compile` 时同样如此，因为完整性关卡在编译关卡通过后才运行。`static_analysis` 照常运行。状态取自完整性关卡：`FAIL` 得 `STATIC_ANALYSIS_WARNING`，`ERROR` 得 `TOOL_ERROR`，`TIMEOUT` 得 `TIMEOUT`；完整性关卡没有运行时，状态为 `UNKNOWN`。修复循环中，让完整性通过的候选算作进展，即使随后解锁的关卡找到反例，前提是先前已运行的关卡（`compile`、`static_analysis`）没有失去通过、也没有新增失败

## 代码的写法

### 栈帧大小

完整性关卡以 `-fstack-usage` 编译每个可编辑文件（先以 `-include` 加入一个锚点函数，再加去掉警告控制后的 `compile.flags`，最后是 `-O0 -fno-lto -fembed-bitcode=off`），读取 clang 写出的栈帧大小：超过 1 MiB 的栈帧为 `STACK_FRAME_TOO_LARGE`，clang 标为 `dynamic` 的栈帧（运行时才分配的栈：VLA、`alloca`、`_alloca`）为 `UNBOUNDED_STACK`。锚点让 clang 为每个生成代码的文件写出栈用量文件；没有写出时（例如 `-emit-llvm`）或编译的退出码不是 0，完整性关卡为 `ERROR`。VLA / `alloca` 检查（`UNBOUNDED_STACK`）以三种方式编译每个文件（与前面完全相同的命令不再重复运行，每种方式各自判定同一结果）。

第一次带上 `compile.flags`，失败即关闭：只有每一行错误都是解析得出的 VLA / `alloca` 诊断时才算通过。第二次把 `compile.flags` 中的系统 include 选项（`-isystem`、`-idirafter`、`-iwithsysroot` 等）改成放在规格 include 目录之后的 `-I`，保持它们在 `compile.flags` 中的顺序，并去掉 `--system-header-prefix=`；`-idirafter` 的目录因此会先于工具链自己的头文件被搜索，所以这次运行可能在正式构建能编译的情况下编译不过。第三次不带 `compile.flags`，与旧版相同，同样失败即关闭，所以只靠某个 `compile.flags` 项才能编译的文件会得到 `ERROR`：include 目录请放在 `sources.include_dirs`，宏请放在 `compile.defines`。只有第二次运行只增加违规而不会失败：它编译不过时，它输出的 VLA / `alloca` 诊断仍算作违规，其他错误行被忽略；但它超时或编译器无法运行时仍然算数。因此系统 include 选项、module map 与强制包含头文件中的 pragma，都无法隐藏不带它们时会被报告的 VLA，而编译器自己的系统头文件（libstdc++）仍是系统头文件

### 三字符序列

可编辑的 C 代码中任何位置（包括注释与字符串字面量）出现三字符序列（`??/`、`??=` 等）即为 `TRIGRAPH`：clang 在 ISO C 模式（`-std=c17`）下以及 Frama-C（它的 gcc 以 `-std=c11` 运行）会替换三字符序列，CBMC 以 gcc 的 gnu 模式预处理则不会，所以注释结尾的 `??/` 只会对其中一方隐藏下一行。原始字符串前缀（`R"`、`u8R"`、`LR"` 等）为 `TOOL_DIVERGENCE`：gcc 的 gnu 模式把它读成原始字符串字面量，clang 在 C 中读成标识符加字符串。字符串或字符字面量带 `L`、`u`、`U` 或 `u8` 前缀，在含 `cbmc` 或 `wp` 的规格中，出现在可编辑源码中，或出现在可编辑单元及其头文件行宏展开之后，均为 `TOOL_DIVERGENCE`；修复无法改动受保护头文件，因此那里的这类发现会以 `REPAIR_EXHAUSTED` 结束。

`cbmc` 与 `inductive` 关卡还会读取各自的 `cbmc --preprocess` 文本：其中任何一行上带前缀的字面量，无论 linemarker 或 `#line` 指名哪个文件（例如在 harness 中用 `L ## s` 拼接出的），均为 `ERROR`（`TOOL_ERROR`）。原因：CBMC 对这类字面量的解码与 clang 不同（非 ASCII 源字节、`u8` 中大于 0x7f 的转义、`u` 字面量中大于 U+FFFF 的字符不拆成代理对、`u'c'` 的类型）。`#elifdef` / `#elifndef`（C23）是 `TOOL_DIVERGENCE`：clang 与 CBMC 的 gcc 会处理它们，Frama-C 的 gcc `-std=c11` 不会。`__FILE__` 也是 `TOOL_DIVERGENCE`，因为 `-fmacro-prefix-map=` 只改变 clang 的值

### 类型选择与隐藏调用

完整性关卡在可编辑代码中以及宏展开之后（因此受保护头文件的宏在可编辑代码使用处也会被抓到）拒绝：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type` 为 `TOOL_DIVERGENCE`（CBMC 5.95.1 与 clang 可能选择不同的关联：`long x` 时 `_Generic(x, long: 1, long long: 2)` 在 clang 下为 1、在 CBMC 下为 2）；`mode` 属性为 `TOOL_DIVERGENCE`（CBMC 忽略它：`mode(QI)` 类型在原生构建中为 1 字节，在 CBMC 中为 4 字节）；`cleanup` 属性为 `CONSTRUCTOR`（CBMC 与 Frama-C 都不会调用清理函数，所以其中的访问从未被检查）

### 两个前端读法不同的词

适用于含 `cbmc` 或 `wp` 的规格。每一组都用 clang 18 与 CBMC 5.95.1 测量过；在有本规则之前，它们都能得到 `VERIFIED_BOUNDED`，而编译出的程序有越界访问。clang 丢弃而 CBMC 保留为名称的词：`_Nonnull`、`_Null_unspecified`、`_Nullable`、`_Nullable_result`、`__pascal`、`__regcall`、`__arm_streaming`、`__arm_streaming_compatible`、`__module_private__`（`long __pascal (slot);` 对 clang 是声明 `slot`，对 CBMC 是声明函数 `__pascal`）。类型：`_Float16`（CBMC 把 `+x` 提升为 `float`，并对每次运算舍入）、`_Float32x`、`_Float64x`、`_Float128x`、`__float80`、`__bf16`、`_Decimal32`、`_Decimal64`、`_Decimal128`，带后缀 `f16`、`f32x`、`f64x`、`w`、`df`、`dd`、`dl` 的常量，`long double`（编译出的程序用 80 位 x87，CBMC 用 IEEE binary128：`1.0L + 0x1p-70L == 1.0L` 只在编译出的程序中成立）连同它的 `L` 常量，`_Complex` 与虚数常量（对齐与乘积不同），以及系统头文件用这种类型声明的名称和带这种类型的内建函数（`f32xsqrtf64`、`fabsl`、`strtold`、`conj`、`__builtin_fabsl`）。

`long double` 的 `sizeof`、`_Alignof`、`_Alignas` 与 `max_align_t` 两边一致，仍可使用，`DBL_MAX`、`DBL_MIN`、`DBL_EPSILON`、`DBL_TRUE_MIN` 也一样。类型选择：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type`，以及 `__auto_type`（`__auto_type s = "abc";` 对 clang 是指针，对 CBMC 是数组；`<stdatomic.h>` 的原子宏会用到它）。说明工具能算出什么的内建函数，在受保护头文件与 harness 中查找（可编辑代码由完整性关卡的另一条规则拒绝）：`__builtin_constant_p`、`__builtin_object_size`。CBMC 自己计算其调用、因而忽略项目所给函数体的函数名，在受保护头文件与 harness 中查找（可编辑代码中的定义由“[外部符号（C）](#外部符号c)”一行的规则拒绝）：`__popcnt`、`__popcnt16`、`__popcnt64`、`__lzcnt`、`__lzcnt16`、`__lzcnt64`。

CBMC 忽略的属性：`mode`（任何写法都拒绝，虽然 CBMC 会采用 `mode(__DI__)` 之类的写法）、`cleanup`、`ext_vector_type`、`address_space`、`matrix_type`、`ms_struct`。`__PRETTY_FUNCTION__`（对 clang 是整个签名，对 CBMC 只是函数名），唯一例外是作为 glibc `__assert_fail` 的最后一个参数，`assert` 会放在那里。属性中圆括号不配对的字符串或字符字面量：CBMC 跳过属性时连引号内的括号也计数，所以 `annotate("))); return 3; ...")` 对 CBMC 是代码。数组指定初始化的范围：CBMC 把 `[0 ... 7] = 9` 读成 `[0] = 9`，请逐一写出元素或用循环填入（`case 1 ... 5:` 的范围两边读法相同，仍可使用）。

在受保护头文件与 harness 中（可编辑代码由完整性关卡的另一条规则拒绝），让 clang 以另一种方式计算整个函数的写法：属性 `target`、`target_clones`、`cpu_specific`、`cpu_dispatch`（有 FMA 时 clang 对 `a * b + c` 只舍入一次，CBMC 舍入两次），以及 pragma `clang fp`（`eval_method(double)`）、`clang attribute` 与 `STDC FENV_ROUND`；clang 会展开 `clang fp` pragma 中的宏，而预处理后的文本看不出来，所以 `contract(off)` 也拒绝：请写 `#pragma STDC FP_CONTRACT OFF`。操作数除名称、成员、元素、调用、类型转换、常量与算术之外还含有其他内容的 `typeof`：CBMC 给比较、`!a`、`a && b` 与 `a || b` 的类型是 `_Bool`（构建中是 `int`），不把 `c ? a : b` 与 `a ?: b` 提升为 `int`，并保留 `(x, array)` 中的数组。因此含有 `__typeof__(a) x = (a);` 的宏，`MOST(n + 1, p->size)` 可以接受，`MOST(n > 1, k)` 与一个 `MOST` 套在另一个里则拒绝，其中数组大小里的移位（`__typeof__(char (*)[1 << 3])`）也拒绝，因为没有工具会报告其中位数过大的移位：请先把值放进变量。

字符串与字符字面量中的转义：后接数字的八进制转义（`"\1011"` 在构建中是两个字符，对 CBMC 是一个；请写 `"\101" "1"`）、`\8`、`\9`、`\e` 与 `\E`（请写 `\033`）、带大括号的转义（`\x{41}`、`\o{101}`、`\u{e9}`、`\N{...}`），以及 `-funsigned-char` 下大于 127 的字符常量（`'\xff'`；在每个单元的文本中查找）。在可编辑代码中（包括宏展开之后），每一项都是 `TOOL_DIVERGENCE`（`integrity` 失败，修复循环可以改写代码）。在受保护头文件或 harness 中，则在 `cbmc --preprocess` 输出的文本中查找：`cbmc` 关卡为 `INCONCLUSIVE`（反例仍会报告；`details.front_end_words` 与 `front-end-word` 诊断给出文件与行），`wp` 关卡对受保护头文件同样为 `INCONCLUSIVE`，`inductive` 关卡对其 harness 为 `ERROR`。

系统头文件的文本不查找。字符串与字符字面量会跳过，但含有 `??` 或不成对引号的行除外；这种行上的属性会被报告，因为它的结尾不确定。受保护头文件或 harness 中延伸到 `#pragma` 行的属性也会被报告：CBMC 会计入该行的括号，clang 不会。没有规则检测 harness 自己给编译器内建函数写的函数体（`static int __builtin_popcount(unsigned x) { ... }`），CBMC 忽略它：只有原生重放的输入得到错误结果时才会拒绝。检测不到：既不改变大小也不改变调用的属性

### 预定义宏

仅适用于含 `cbmc` 或 `wp` 的规格。把 clang 在编译关卡选项（`-std`、`compile.flags`、`compile.defines`）下的预定义宏，与 gcc 在各验证器自身预处理方式下的预定义宏比较。CBMC：`-D__CPROVER__ -m64`、`-funsigned-char`、`-std=gnuNN`、它收到的 `-D` 定义，然后是它的 x86-64 定义（`__LP64__`、`__x86_64__` 等），顺序与 CBMC 调用 gcc 时相同。Frama-C：`-undef -nostdinc` 加 machdep 的内建宏（`frama-c -print-machdep-builtin-macros`，其中定义了 `unix` 与 `linux`）、`-D__FRAMAC__ -std=c11` 与 `compile.defines`。可编辑代码中用到取值不同的宏即为 `TOOL_DIVERGENCE`。需要 `gcc`，`wp` 还需要 `frama-c`；缺少时完整性关卡为 `ERROR`

## 函数与对象的名称

### 外部符号（C）

完整性关卡读取每个可编辑单元的 clang AST（`-ast-dump=json`，使用编译关卡的选项，去掉 `-save-temps`），以及 harness 和 inductive harness（各以语言标准与 CBMC 的 gnu 模式）、测试驱动程序（语言标准）和每个可编辑单元（CBMC 的 gnu 模式）预处理文本中的系统头文件部分。它还对受保护头文件声明的名字运行一次 gnu 模式的 clang 探测（`-undef -fno-gnu-keywords -fno-asm`，与 `compile.flags` 无关）。外部定义必须是目标函数，或受保护头文件在文件作用域以外部链接声明的函数或对象（宏、`static` 或 `static inline` 辅助函数、结构体成员、形参都不算）。它不得是库名字（目标函数也不例外），否则为 `SYMBOL_OVERRIDE`。

使用库名字的目标函数有单独的消息：受信任的代码（harness、CBMC 的库模型、系统头文件的内联函数）可能按这个名字调用库函数，这时就会运行可编辑的函数体，所以修复方法是在 spec、受保护头文件、harness 和测试驱动程序中给目标函数改名并重新批准（`leanc spec approve`）；只编辑可编辑文件无法修复。目标函数是 `main`、`nondet_*` 名字、保留名字或在 Lean C 的 C 库列表中（例如 `write`）时，以前就已被拒绝，仍然使用原来较短的消息；修复方法同样是改名。可编辑代码的 `static` 函数也不得使用这四类名字，不论定义怎样书写（`static unsigned (__popcnt)(unsigned x)`、旧式形参、由宏拼接的名字）：CBMC 自己计算对 `__popcnt` 等名字的调用，忽略函数体。同理，受保护头文件不得给编译器内建函数写函数体（`static int __builtin_popcount(unsigned x) { ... }`）：`TOOL_DIVERGENCE`，报告在头文件上。

一个名字是库名字（取第一个匹配的理由），如果它在 Lean C 的 C 库列表中、是 ISO C17 库名字、是 CBMC 5.95.1 有模型的函数或其模型内部定义并调用的函数（`pthread_mutex_cleanup`、`pthread_rwlock_cleanup`）、由 harness、inductive harness、测试驱动程序或可编辑单元的系统头文件声明、是 clang 在该单元中或在 gnu 模式探测中认识的 C 库内建函数，或者（最后）在固定的 glibc 2.39 列表中（glibc 头文件对 clang `-std=gnu17 -D_GNU_SOURCE`、gcc `-std=gnu17 -D_GNU_SOURCE` 或 clang `-std=gnu99 -D_XOPEN_SOURCE=600` 声明的、或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以默认符号版本导出的 3,011 个名字，由 `python -m scripts.glibc_names` 重新生成）。

受保护头文件声明的保留名字（`__x`、`_X`）永远不是项目 API：可编辑代码直接调用它为 `DANGEROUS_IMPORT`，但受保护头文件自己的宏或 `static inline` 辅助函数仍然可以调用它（见下文）。导入必须在允许清单中、由另一个可编辑文件定义、由受保护头文件声明且既不是库名字也不是保留名字，或者只经由受保护头文件自己的宏或 `static inline` 代码到达：对函数，头文件文本必须写出 `name(`；对对象，该名字不得在可编辑文本中任何地方被声明。否则为 `DANGEROUS_IMPORT`。仅因受保护头文件把它声明为项目 API 而被接受的名字，以及受保护头文件自己的宏或 `static inline` 代码调用、且不因其他理由是库名字的保留名字（不论在哪里声明，或完全没有声明），在没有其他可编辑文件定义它时，还必须由 spec 指定的每个原生驱动程序（`tests.driver`、`lean.vectors.driver`）定义，即使 `gates` 不含构建该驱动程序的关卡，否则原生程序会从系统库取得它；完整性关卡用 sanitizer 构建的编译选项加 `-c`（去掉 `-save-temps`）编译 spec 指定的每个原生驱动程序，并用 `nm` 读取它的外部定义（弱定义和公共定义也算）；sanitizer 关卡与 Lean 向量链接这个目标文件。

否则为 `DANGEROUS_IMPORT`，并有单独的消息：它指出声明该名字的头文件（或说明只有受保护头文件的代码调用该名字）和缺少定义的驱动程序，首先建议在可编辑文件中定义它（保留名字除外），其次是在驱动程序中定义它（保留名字还要在 harness 中定义）并重新批准；受保护头文件只给出原型的库函数有单独的消息，它首先建议从受保护头文件自己的宏或 `static inline` 辅助函数调用它，只有当这个名字本应是项目函数时才建议改名。受保护头文件声明了该名字时，消息会说明修复需要修改受保护文件并重新批准（`leanc spec approve`）。clang 运行失败或输出无法读取时为 `ERROR`，超时为 `TIMEOUT`。可编辑代码定义了验证 harness 也在不同文件和行定义的函数或对象时，`cbmc` 关卡为 `ERROR`（`TOOL_ERROR`，退出码 30）

### 库函数（C）

可编辑代码可以调用 `abs`、`atoi`、`atol`、`atoll`、`bzero`、`calloc`、`div`、`fprintf`、`fputc`、`fputs`、`free`、`labs`、`ldiv`、`llabs`、`lldiv`、`malloc`、`memcmp`、`memcpy`、`memmove`、`memset`、`printf`、`putc`、`putchar`、`putchar_unlocked`、`puts`、`realloc`、`snprintf`、`sprintf`、`strcat`、`strchr`、`strcmp`、`strcpy`、`strlen`、`strncat`、`strncmp`、`strncpy`、`strrchr`、`strtol`、`strtoll`、`strtoul`、`strtoull` 与 `<ctype.h>` 的函数（`isdigit`、`toupper` 等），并使用 `assert`、`errno`、`stdout` 和 `stderr`。`memchr`、`strnlen`、`strstr` 也被接受，但 CBMC 5.95.1 没有它们的函数体，调用后 `cbmc` 关卡只会是 `INCONCLUSIVE`。其他库函数被拒绝时，消息会给出可行的做法：只从受保护头文件自己的宏或 `static inline` 辅助函数调用它；CBMC 没有模型时（`qsort`、`strtod`）还要在 harness 中定义它。这两个文件都要批准，因此该函数体成为规格的一部分。

`<ctype.h>` 的函数与从字符串读取数字的函数给出 glibc 在 C locale 中的结果（同时调用 `setlocale` 或 `uselocale` 的程序会被拒绝，不论 harness 给它们什么函数体）。字符必须是 `EOF` 或 `unsigned char` 的值（以负的 `char` 调用 `isdigit(c)` 是反例：请写 `isdigit((unsigned char)c)`），成立的类别是任意正数（宏 `isdigit` 为 2048），用 `-O1` 以上时 `toupper(c)` 与 `tolower(c)` 要写成 `(toupper)(c)` 与 `(tolower)(c)`（glibc 的宏此时使用会被拒绝的 `__builtin_constant_p`），`atoi`、`atol`、`atoll` 读到的数必须能放进返回类型，n 个字符的文本需要大于 n 的 `unwind`。

CBMC 的比较函数、`realloc`、`strcat`、`strncat`、`putchar`、`puts`、`fputs`、`printf`、`fprintf`、`tolower`、`toupper`（程序使用 `errno` 时还有 `malloc` 与 `calloc`）模型漏掉 C 库会给的结果，`strcpy` 与 `strncpy` 的模型会拒绝正确的复制；`sizeof` 除了元素个数还乘以别的数或经过类型转换时，CBMC 5.95.1 给内存块的大小与程序要求的不同（`malloc((n + 1) * 2 * sizeof(int))` 只有一半；Lean C 会发现并用大小正确的内存块重跑，所以写成 `个数 * sizeof(类型)` 较快）；Lean C 以自己的模型回答这些调用，所以只能使用比较结果的符号（以相同字符串调用两次可能得到不同的值，构建中也是如此：请比较符号，不要比较结果），`realloc(p, 0)` 视为已释放且可能返回 `NULL`，`puts`、`fputs` 与 `%s` 会读取整个字符串，或读到精度允许的长度（没有结尾的字符串是反例）。

`strcpy`、`strcat`、`strncpy` 与 `strncat` 可以在同一个结构体、表格或堆内存块的两个数组之间复制（`strcpy(user->full, user->first)`，把表格的各行上移）；复制写入自己读取的文本中的字节（`strncpy` 总是写入全部 n 个字节），或 `strncat` 读取它所延长的文本，才是反例。如果程序有任何文本经由 Lean C 看不到全部数组的指针复制（把四者之一当作函数指针、由结构体、一行或单个成员得到的字符指针、保存在内存中的成员数组指针、叠放在另一个数组上的结构体、假设中的复制），同一对象内的复制就是 `UNKNOWN`：请写出数组本身，或经由缓冲区复制。

`snprintf` 与 `sprintf` 对 `%d`、`%i`、`%u`、`%x`、`%X`、`%o`、`%c`、`%s` 及其标志、宽度、精度和长度写出与 C 库完全相同的文本，对 `%p` 写出长度可能的任意文本。文本超出缓冲区或覆盖自己的字符串实参，都是反例。离开调用所写的成员或矩阵的一行（`r->name`、`table[i]`、`table + i`、`r->name + n`、`n > 3 ? r->name : r->code` 的两个分支）也是反例，`puts`、`fputs`、`%s`、`atoi` 或 `strtol` 读取时也一样：文本的结尾，或精度允许的全部字符，必须位于该数组之内，而且 `table` 必须有第 `i` 行。

结构体末尾长度为 0 或 1 的数组，只有经由指向该结构体的指针（`p->data`）时才可以更长；在变量或 union 中（`u.item.data`），文本与下标都以声明的长度为准：请声明为 `char data[]`。看不出这种实参中的指针指向什么时（`__typeof__`、`float *`、有两种含义的 `typedef` 名称），该调用被拒绝（`TOOL_ERROR`）：请把数组转换为 `char *`。经由局部指针变量、形参或函数返回值到达时，Lean C 也检查该数组；经由存在内存中的指针到达时，按“[CBMC 漏掉的检查](gate-cbmc.zh-Hans.md#cbmc-漏掉的检查)”一行所述检查，例外列在[限制一节](limitations.zh-Hans.md)；`verification.unwind` 必须大于最长的字符串。

`memcpy`、`memmove`、`memset` 与 `bzero` 也由自己的模型回答：大小不是常量的调用之后，CBMC 的模型会让最后一个元素保持原值。这样的调用若写入超过约 1000 字节、元素长于一个字节的数组，或写到任何超过几百字节的对象中不是常量的位置，仍可能需要数 GB 内存：请以较小的大小常量验证。`snprintf` 或 `sprintf` 写入大小不是常量的堆内存块时也是（`n = snprintf(NULL, 0, ...); p = malloc(n + 1);`：一个短字符串加三个数字就用掉 4 GB 以上）：请让内存块容得下最长的文本，例如 `malloc(48)`。

写入会增长的缓冲区（`realloc`，或新内存块加复制）时，如果程序还在某个条件之下建立堆上的记录，或建立超过 8 个，也可能如此：请不带条件地建立它们，或改用变量。下列情形 `cbmc` 关卡保持 `INCONCLUSIVE` 并指出位置：四个 `printf` 函数的格式不是字符串字面量、含 `%n`，或实参类型与转换读取的不同（以 `%d` 输出 `long`：请先转换类型）；`snprintf` 或 `sprintf` 使用其他转换（`%f`）；在 `inductive` 关卡中还有所有 `snprintf` 与 `sprintf`，以及实参不是字符串字面量的 `%s`（其他字符串用 `fputs` 输出）；`memcmp` 比较含填充字节的记录（改为比较成员）或经由指针调用；harness 使用 CBMC 内建的 `__CPROVER_array_copy`、`__CPROVER_array_replace`、`__CPROVER_array_set`（inductive harness 还有 `__CPROVER_havoc_slice`），它们会同样漏掉字节（改用 `memcpy`、循环或 `__CPROVER_havoc_object`）；调用 CBMC 模型未经测量为完整的库函数（`sqrt`、`pow`、`strerror`、`setlocale` 等；请在 harness 中给它函数体；`__builtin_abs` 请改用 `abs`）。

harness 调用 `__CPROVER_allocate` 为 `TOOL_ERROR`，因为这种内存块的大小也可能与要求的不同：请调用 `malloc` 或 `calloc`。代码自行声明库函数而不包含头文件时，若在库函数用整数之处写成 `float`（或相反），会被拒绝。`_GNU_SOURCE` 之类的特性测试宏要放在 `compile.defines`，不要写在源代码中。`T a[n][k]` 这样的参数是 `UNBOUNDED_STACK`，CBMC 5.95.1 也会因此中止：请传入一维指针和各个大小

### 驱动程序的定义（C，Linux）

测试与 Lean 测试向量必须运行已批准驱动程序自己的函数与对象。可编辑代码定义了原生驱动程序以弱符号或 common 符号定义的名称时，完整性关卡报告 `SYMBOL_OVERRIDE`，因为链接器会采用可编辑代码的定义；驱动程序中目标函数的弱桩函数也算。可编辑代码中的弱定义或 common 定义（属性 `common`，或使用 `-fcommon` 而没有初始值）也是 `SYMBOL_OVERRIDE`：链接器可能采用驱动程序的定义。之后驱动程序的目标文件在链接时输出 GNU ld 的链接映射，只有当驱动程序定义的每个外部名称在程序中都位于它自己的节与偏移处，而且没有链接器脚本参与时，`sanitizer` 关卡与 Lean 向量才会通过：`compile.flags` 中没有 `-T` 选项，也没有内容多于 `INPUT` 与 `GROUP` 的文本文件函数库。

链接器脚本可以改绑、清空或丢弃驱动程序或 sanitizer 运行时的定义，而链接映射不会全部显示。其他情形为 `ERROR`（`TOOL_ERROR`）；测试失败仍照常报告。结果在 `details["driver_bindings"]`；其中 `replaced` 是被 sanitizer 运行时或链接器自己取代的驱动程序定义（弱定义的 `xdr_int`、`_end`）：没有测试因此失败时关卡仍会通过。C++ 与 Linux 以外的系统显示 `not checked`。Lean C 只读取 GNU ld 的链接映射，所以由其他链接器链接的程序（`-fuse-ld=lld`，或 clang 自身默认使用其他链接器）在测试通过时结果为 `ERROR`。

会被拒绝的诚实项目：驱动程序带有本就要由可编辑代码取代的弱默认定义、头文件以 `-fcommon` 共享暂定定义的对象、选择其他链接器的 spec，以及任何链接器脚本，包括只安排节或只定义常量的脚本

### 对象或函数的第二个名称

适用于含 `cbmc`、`inductive` 或 `wp` 的规格。受保护头文件中的 `extern int g_b __asm__("g_a");` 使 `g_b` 与 `g_a` 对编译器而言是同一个对象。Frama-C 保留两个变量，所以 `g_a = 1; g_b = 5; return g_a;` 曾被 `PROVED` 为返回 1；CBMC 会遵循普通的标签与 `alias` 属性，但不遵循函数内的标签、以 `\01` 开头的标签、`#pragma redefine_extname` 或函数之外的汇编，这些曾得到 `VERIFIED_BOUNDED` 或 `VERIFIED_INDUCTIVE`。该关卡读取可编辑源文件的 clang 语法树（CBMC 关卡还读取自己的 harness），对项目文件中每个代表其他符号而非自身名称的声明以 `UNKNOWN` 结束，并指出文件、行号与名称：asm 标签（包括全局寄存器变量，也包括写在 `sizeof` 或数组长度里、作用到后面声明的标签）、`alias`、`weakref`、`ifunc` 与 `internal_linkage`（每个文件各有一个对象）属性、`#pragma redefine_extname` 与 `#pragma weak b = a`（也包括用于系统头文件的函数）、函数之外的任何汇编、glibc 为自己的变量取的第二个名称（`__timezone`、`__environ`）、这些文件只声明而由链接器定义的名称（`__start_<section>`、`__stop_<section>`、`__bss_start`、`end`），以及这些文件没有定义其名称的 weak 声明（编译出的程序中它的地址为 0，验证器从不这样认为；其他文件中的 `static` 或 `inline` 定义不算）。

CBMC 关卡还会拒绝只在部分声明中带有 `section` 属性的对象或函数，因为 CBMC 会把它当作两个对象。各关卡都拒绝调用方式属性（`ms_abi`、`vectorcall`、`preserve_most`、`pass_object_size` 等）只写在部分声明中的函数、函数指针或成员：构建出的程序此时用函数不会读取的寄存器传递实参，而验证器都看不到；请处处包含同一个头文件。系统头文件内部的标签（`scanf`、`strerror_r`、`lseek64`）、重复自身名称的标签，以及局部变量的 `register int x __asm__("ebx")` 可以接受。请让每个对象和函数只有一个名称；函数需要另一个名称时，写一个调用它的 `static inline` 函数

## 文件与编译器选项

### 快照时间

Lean C 把源码复制到运行的 `snapshot/`，并给其中每个文件各自不同的整秒修改时间。gcc（`cbmc --preprocess`、`goto-cc`、Frama-C）在之前打开过的某个文件大小相同、字节相同（忽略开头的 UTF-8 BOM）、秒数相同且已被标为 `#pragma once` 或被 `#import` 时，会跳过该文件；clang 则会进入。两个副本若在同一秒写入，第二个字节相同的 `#pragma once` 头文件就只会对 CBMC 消失。在含 `cbmc` 或 `wp` 的规格中，integrity 会再次检查这些时间：两个快照文件落在同一秒即为 `ERROR`（`TOOL_ERROR`）。每个列出的名称都单独复制，所以在项目中是同一文件硬链接的两个列出文件，在任何规格中都是 integrity `ERROR`：通过这两个名称引入的 `#pragma once` 头文件，项目构建只进入一次，快照构建则进入两次

### 只读已批准文件

只有当关卡所运行的已批准程序在没有可编辑文件时仍然相同，关卡才会通过。每次运行都有一个只含受保护文件的 `approved/` 目录。在 `cbmc` 与 `inductive` 关卡中，`cbmc --preprocess` 从该目录再读一次 harness，输出的文本必须相同。在 `sanitizer` 关卡与 Lean 测试向量中，clang 在该目录中用同一命令再编译一次驱动程序，写出的目标文件字节必须相同；这涵盖 `#include`、`__has_include`、包含搜索顺序、`.include` 与 `.incbin`（使用 `__TIME__` 的驱动程序以固定时钟比较）。harness 或驱动程序进入可编辑文件，或以经过 `/proc` 或 `/dev` 的路径进入任何文件，都会被指名拒绝。harness 使用这样的路径时更早被拒绝：integrity 把该文件声明的每个名称当作函数库名称（可编辑代码定义了其中之一时为 `STATIC_ANALYSIS_WARNING`，被包含的源文件就是如此），而且必须能在没有项目自己的头文件时读懂该文件（否则为 `TOOL_ERROR`）；两者都通过的文件则停在 `cbmc` 关卡的文本比较（见下文“[程序文本](gate-cbmc.zh-Hans.md#程序文本cbmc)”，`UNKNOWN`）。

出现差异为 `ERROR`（`TOOL_ERROR`），超过时限为 `TIMEOUT`；测试失败、反例或尚未完成的证明仍照常报告，差异则以诊断（规则 `editable-dependence`）列在旁边，除非关卡在这项比较之前就已停止（例如契约文件被拒绝）。编辑可编辑文件无法消除它，因此 `run` 与 `repair` 此时不调用 provider（见 [`compile.flags` 一行](#compileflags)）。有些诚实的项目会被拒绝：`#include` 可编辑源文件的 harness 或驱动程序（unity 或白盒构建），以及文本取决于某个可编辑文件是否存在的已批准文件；若要调用可编辑文件的函数，请在受保护头文件中声明它，并去掉可编辑文件中的 `static`；已批准文件所需的宏、类型与表格请放进受保护头文件；询问可编辑文件是否存在的 `__has_include` 请删除。没有 bwrap 时，内联汇编中指向项目或运行目录的路径不会被发现

### `compile.flags`

每一项都是一个选项，值直接接在选项后面（`-Iinclude`、`-DNAME=1`、`-std=c17`、`-includepre.h`）。规格验证拒绝输入文件、`-` 与 `--`。完整性关卡会询问 clang（`clang -### <项>`）某一项是否把下一项当作自己的值（`-I -Wno-such-dir`、`-iprefix -funsigned-char`）；这样的项得 `TOOL_ERROR`，因为 CBMC 转换与栈检查把每一项都当作独立选项读取。另外拒绝：`-fsanitize*` / `-fno-sanitize*`（sanitizer 由 `tests.sanitizers` 决定），以及把参数交给内部工具或替换工具链的选项：`-X...`（`-Xclang`、`-Xanalyzer`、`-Xlinker` 等）、`--for-linker`、`-mllvm`、`-Wp,` / `-Wa,` / `-Wl,`、`--analyze...`、`@file`、`--config`、`-fplugin` / `-fpass-plugin`、`-ccc-*`、`-B` / `--prefix`、`--ld-path` / `-fuse-ld=<path>`、`-resource-dir` / `--resource-dir`、`--sysroot` / `-isysroot`、`-ivfsoverlay` / `-vfsoverlay`、`--gcc-toolchain` / `--gcc-install-dir`、`-nostdlib` / `--no-standard-libraries` / `-nodefaultlibs` / `-nostartfiles`、`--driver-mode`。

改变预处理器输出或在生成代码之前就停止的选项也会被拒绝，因为完整性关卡以 `compile.flags` 读取预处理后的源码：`-E`、`-P` / `--no-line-commands`、`-C` / `-CC`、`-d*`（`-dM`、`-dD` 等）、`-M` / `-MM`、`-fdirectives-only`、`-frewrite-includes`、`-fuse-line-directives`、`-fkeep-system-includes`、`-fminimize-whitespace`、`-traditional-cpp`、`-fsyntax-only`、`-fdriver-only`；预处理输出中没有该文件的 linemarker 时为 `ERROR`。改变 C 源码分词方式的选项也会被拒绝，因为 CBMC 以 gcc 的 gnu 模式（最高 gnu11）预处理，Frama-C 以 gcc 的 `-std=c11` 预处理：strict C89/C90（`-std=c89`、`-std=c90`、`-std=iso9899:1990`、`-std=iso9899:199409`、`-ansi`，它们没有 `//` 注释）、C23（`-std=c23`、`-std=c2x`、`-std=gnu23`、`-std=gnu2x`，它们有数字分隔符），以及 `-fdigraphs` / `-fno-digraphs`。

`-Wwrite-strings` 会被拒绝：clang 把它转成 `-fconst-strings`，让字符串字面量的类型变成 `const char[N]`，而没有任何验证器套用这一点。静态分析收到其余参数。CBMC 会收到 `-D`、`-I`、`-std=` / `--std=` 与 `-funsigned-char`（有符号 `char` 是 CBMC 在 x86 上的默认），GCC 的长拼法（`--define-macro=`、`--undefine-macro=`、`--include-directory=`、`--unsigned-char`、`--signed-char`）也一样，但绝不会收到 `NDEBUG`。CBMC 从不收到 `-U`：排在同名 `-D`（函数式宏也一样）之后的 `-U` 会去掉那个 `-D`，而每个 `-U` 都会被列为未套用。

警告与 `-g` 参数没有语义影响，但 `-Wdeprecated` / `-Wno-deprecated` 除外：它们在 C++ 中决定 `__DEPRECATED`，因此会保留给栈检查。其余参数列在假设“compile.flags not applied by CBMC”中，而且只有证明它们不改变 CBMC 所检查的程序时，`cbmc` 关卡才会通过。至多改变预定义宏的选项（`-O2`、`-fPIC`、加固、链接）：有无这些选项时 `clang -E` 输出的项目代码行必须相同，并且在有优化级别时项目代码行不得含有允许优化器改变浮点运算的 pragma（`float_control`，以及任何形式的 `clang loop`：`vectorize(enable)` 会以别的顺序把各数相加）。

影响会出现在 clang 未优化 LLVM IR 中的选项（`-march=`、`-mavx2`、`-ffreestanding`、`-fshort-enums`、`-mlong-double-64`、`-fmacro-prefix-map=`、`-isystem`、`-U` 等）：有无这些选项时每个可编辑单元的 IR 必须相同（若 CBMC 读到的文本只在代码上与 clang 的一致，则比较该文本的 IR）；它们启用 FMA 指令时，IR 中也不得有 clang 可以融合的乘加（`-ffp-contract=off`）。其他选项（`-ffast-math`、`-Ofast`、`-ffp-contract=fast`、`-fshort-wchar`、`-fcommon`、`-L`、`-T`、Lean C 不认识的选项）一律拒绝。被拒绝的选项使原本通过的 `cbmc` 关卡改为 `INCONCLUSIVE`（`UNKNOWN`），并在摘要中指明；反例仍会报告。

最后一类与强制包含只看规格就能判定：`spec approve` 与 `spec review` 会警告，`inductive` 关卡在构建前停止，`run` 与 `repair` 不调用任何 provider。其他类别中，如果第一次验证已经拒绝某个选项，`run` 与 `repair` 也不会为修复调用 provider：除非修复后的代码不再依赖该选项，否则同样无法通过验证。harness（连同它包含的头文件）中有两个工具读法不同的词、文本、枚举或位域操作数、初始值或大小常量，或有会赋值的条件时，有契约的循环调用了 inductive harness 中含有循环的函数时，以及“[只读已批准文件](#只读已批准文件)”与“[驱动程序的定义](#驱动程序的定义clinux)”两行的问题仍在时，也不调用 provider，因为任何候选都改不了它们；各关卡把这些问题一并列在 `details.approved_file_problems`。如果这类问题要到后面的某次验证才显现（大小常量在通过之前最后才比较），修复轮次就此结束，消息会指明原因。

只在可编辑源文件中出现的差异（例如它调用了受保护头文件中的某个辅助函数）不会结束修复：别的候选可以不用它。强制包含（`-include`、`--include=`、`-include-pch`、`-imacros`、`--imacros`，列在 `details.compile_flags.forced_includes`）插入的文本由 clang 编译而 CBMC 从未看到，因此同样使原本通过的 `cbmc` 或 `inductive` 关卡改为 `INCONCLUSIVE`。对 WP 而言，每一项要么被套用，要么没有语义影响（警告与 `-g` 参数，同上），要么未被套用。只有当构建的 `char` 符号性与 Frama-C machdep 的相同（`x86_64` 上为有符号）时，char 符号性才算被套用。

构建的符号性取最后一个 char 符号性参数（`-fsigned-char`、`-fno-unsigned-char`、`--signed-char` 为有符号），否则取 `clang <compile.flags> -dumpmachine` 输出的构建目标的默认值：架构 `x86_64`、`i386`、`x32`（CBMC 使用的同一张表）为有符号，其他架构视为未知是否有符号。没有 char 参数时，未知是否有符号的目标（如 `aarch64-unknown-linux-gnu`）会加入未套用项 `(default char of build target ...)`；查询失败或无法解析的三元组无论参数如何都会加入 `(build target unknown: ...)`。最后一个 `-std=` / `--std=` 选择 C11 或 C17（`c11`、`c1x`、`iso9899:2011`、`c17`、`c18`、`iso9899:2017`、`iso9899:2018`）时该参数被套用；它与 `language.standard` 一样以“Frama-C preprocesses and parses the code as c11”披露。

`gnu*` 与其他标准不被套用。其余各项都未被套用，包括 `-D`、`-U` 与 `-I`（Frama-C 只收到 `sources.include_dirs` 与 `compile.defines`）。未被套用的项列在“compile.flags not applied by Frama-C”中（`wp` 阶段的 `details.compile_flags`）。只要有其中任何一项，证明就是 `wp` 关卡的 `INCONCLUSIVE`（`UNKNOWN`），绝不是 `PROVED`，而 Frama-C 模型下的结果保留在 `details.frama_c_model_verdict` 中。此时不会尝试证明修复
