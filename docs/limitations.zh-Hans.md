# 限制

[README](../README.zh-Hans.md) · [English](limitations.md) · **简体中文** · [繁體中文](limitations.zh-Hant.md)

本页列出 Lean C 的已知缺口：结果不涵盖什么、工具看不到什么，以及哪些正确的程序会被拒绝。依赖某个结果之前请先读第一节；其余各节供查阅。只属于某条规则的缺口，写在该关卡的页面上。

目录：

- [结果涵盖什么](#结果涵盖什么)
- [CBMC](#cbmc)
- [`inductive` 关卡](#inductive-关卡)
- [Frama-C/WP](#frama-cwp)
- [头文件、宏与编译器选项](#头文件宏与编译器选项)
- [函数与对象的名称](#函数与对象的名称)
- [大小、时间与无法构建的驱动程序](#大小时间与无法构建的驱动程序)

## 结果涵盖什么

- `VERIFIED_BOUNDED` 受限于已批准的 harness；harness 是否忠实表达需求，仍需由人判断；`leanc spec strength` 给出它会放行的例子，但不能证明它足够强。报告把 harness 的 `LEANC_ASSUME` 列为被覆盖状态的上界，另外列出受保护头文件带进可编辑源文件的假设，并只把 `verification.input_bounds` 当作文档原样写出：没有工具拿它与 harness 比对。可编辑源文件定义非 const 的静态存储期对象或使用 `errno` 时，报告会列出它们：结果只涵盖 harness 所做的调用顺序，从这些对象的初始值开始。

- 已批准的 harness 或测试驱动程序可以从可编辑代码取得它用来对照的内容，而没有关卡会阻止，如果它只使用某个由可编辑代码定义的名称（`crc32` 的情形）。这样的项目可能在目标函数错误时仍得到 `VERIFIED_BOUNDED`。`leanc spec review` 会列出这些名称；批准前须由人判断。inductive harness 也可能如此，而审查对它什么都不列，因为从不读取该 harness：inductive harness 通过只有可编辑代码定义的函数来断言的项目，实测得到 `VERIFIED_INDUCTIVE`，这时检查是拿可编辑代码对照可编辑代码。对 `#include` 可编辑源文件，以及 harness 翻译单元与可编辑单元共有的定义（不论其含义），`inductive` 关卡以 `ERROR` 停止。

- 已批准程序从可编辑代码取得的名称列表（`spec review`、交互式 `spec approve`）只涵盖链接层名称，不包含只有可编辑代码自己使用的名称。每个指定的程序都已按其规则读取时列表即为完整；它并不显示可编辑代码进入已批准程序的所有途径。inductive harness 从不被读取，所以有 `inductive` 段的 spec 的列表永远不完整，而只有 inductive harness 从可编辑代码取得的名称不会列出。`compile.flags` 中指定的链接器输入（`-T` 链接器脚本、`-L` 和 `-l` 函数库）不会被读取：若可编辑代码没有定义某个列出的名称，它可能来自这样的函数库，而链接器脚本可以把驱动程序强定义的名称绑定到另一个定义。

  已批准程序中读取文件的内联汇编（`.incbin`、先用汇编器宏重新定义 `.error` 再 `.include`）不会被这个列表发现；关卡会拒绝这样的驱动程序。显式 COMDAT 组中的驱动程序定义读作强定义，不会列出，尽管同一组中的可编辑定义可以取代它。没有可用的沙箱（无 bwrap）时，已批准文件若包含临时副本之外的路径（例如指向项目的绝对路径），会从那里读取，该文件声明的名称算作函数库名称。函数库名称按 Lean C 固定的清单分类。Mach-O 目标文件：弱定义和 common 定义按同样规则从 `nm -m` 文本读取；这一点未在 macOS 上测试。读取期间若有信号终止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*` 目录。

- sanitizer 只覆盖可信测试实际执行到的路径。除此之外编译器是受信任的：每个形式化结果都是关于 C 源代码的，只有测试案例、Lean 测试向量、原生重放的输入，以及始终不带优化的原生运行（WP）运行编译后的代码。只对少数其他输入出错的编译不会被发现（语料 `gaps/nb6_places_beside_the_end_of_a_table`：clang 18.1.3 在 `-O2`，2^32 个键中有 63 个出错，有无 sanitizer 都一样）；需要 inductive harness 中静态存储期对象的某个起始值才出错的也不会被发现，因为重放无法设置它（`gaps/nb10_size_in_a_static_row`；`main` 内的对象会得到它的值）；只有输入太大、无法为这次运行保存时才出现的错误也不会被发现（`gaps/nb14_size_beside_a_large_page`）。

- 未对齐的访问（`*(const int *)(buf + 1)`）是未定义行为，`cbmc` 与 `inductive` 关卡不会报告它：只有 UBSan 会，而且只在测试执行到的输入上。需要对齐的向量加载目前会被拒绝，但只是记录布局步骤的副作用。读取未初始化的内存，CBMC（该值是任意值，读取本身不算违反）、sanitizer（ASan、UBSan、LSan）和 WP 都不报告；静态分析器只能找到其中一部分。以下情况也没有任何关卡报告：在比较中使用已释放指针的值、传入的元素少于 `int a[static 4]` 所要求的数量、所有编译器都同样折叠的常量溢出（`case` 标签），以及没有 `va_end` 的 `va_start`。

- C++20 没有形式化关卡（CBMC 无法解析现代 C++，ESBMC 尚未集成），因此 C++ 的最佳结果是 `UNKNOWN`。
- Lean 证明的是模型，它与 C 代码之间只通过差分测试向量连接。
- bubblewrap 不是虚拟机；高风险工作请在独立的容器或 VM 中运行。

- 修复策略是纵深防御（文本规则）；真正的防线是受保护的 harness 加上独立验证器。

## CBMC

- CBMC 不对无函数体的函数（如 SIMD intrinsic）建模，也无法套用部分参数（如 `-ffast-math`、`-O2`、`-m*`）：前者使结果不确定，后者除非证明不改变所检查的程序（见[上文 `compile.flags`](gate-integrity.zh-Hans.md#compileflags)），否则也是如此。在 `-O1` 及以上，CBMC 不检查的未定义行为（严格别名、`restrict`、错误的 `const`、`pure` 或 `nonnull` 属性）仍可能使构建结果的行为与 `VERIFIED_BOUNDED` 的程序不同。CBMC 5.95.1 越过 `__builtin_unreachable()` 继续执行而不检查：完整性关卡拒绝可编辑代码使用它，但受保护头文件或 harness 中的 `__builtin_unreachable()` 被执行到时没有规则报告；只有原生重放的输入执行到它时，关卡才不会通过。

  WP 在 Frama-C 的模型下证明代码：Frama-C 未套用的有语义影响的 `compile.flags` 项（如 `-funsigned-char`、`-O2`、`-fwrapv`、`-D`）会使结果无法成为 `PROVED`，因此这样的规格最多是 `UNKNOWN`。默认 `char` 未知是否有符号的构建目标（如 aarch64，也包括 `char` 实为有符号的 arm64 Apple 目标）需要显式的 `-fsigned-char` 才能得到 `PROVED`。与构建目标比较的只有 `char` 符号性：与 Frama-C `x86_64` machdep 的其他机器模型差异（类型大小、`long double`、对齐）不检查。`language.standard` 只披露、不检查：Frama-C 按 C11 解析，那里的其他标准不阻止 `PROVED`。
- 使用 `long double` 或 `_Complex` 的可编辑代码在含 `cbmc` 或 `wp` 的规格中得不到已验证的结果，使用它们的受保护头文件或 harness 也一样：CBMC 5.95.1 对两者的计算都与编译器不同（见“[两个前端读法不同的词](gate-integrity.zh-Hans.md#两个前端读法不同的词)”一行）。系统头文件中内联函数的函数体不查找这些类型。带标识符的 `#pragma pack(push, name, N)` 被 gcc 与 clang 采用、被 CBMC 5.95.1 忽略，结构体布局因此不同。可编辑源文件及其头文件中的情形由记录布局比较拒绝；只有 harness 声明的记录不比较。
- 对 CBMC 而言每次分配都得到新地址：`realloc` 变大的块一定会移动，`free` 之后的地址也不会再被使用。处理另一种情形的代码（`if (grown == old)`）不会被探索。初始值把记录的填充字节设为零，赋值则复制它们；构建不规定它们的值。以 `char` 指针读取它们，或以指向第一个成员的指针调用 `memcmp`，可能以 `VERIFIED_BOUNDED` 结束却是错的；只有对记录本身的 `memcmp` 会被拒绝。没有函数打开过的 `FILE` 对象对 `fputs` 与 `fprintf` 也算是流。没有规则检测这些；原生重放的输入用到这种流时会拒绝。
- CBMC 把指针记为对象与其中的位置，所以只覆盖指针部分字节的写入，在 CBMC 中的含义与编译结果不同。Lean C 会寻找在这种写入之后读取的指针（见[空指针检查之后的指针](gate-cbmc-c-code.zh-Hans.md#空指针检查之后的指针cbmc)）。由程序计算出的两半，或由调用以数的形式传递的两半，算作完整的指针；`inductive` 关卡的 harness 没有自己的这种运行。
- CBMC 会略去汇编语句的作用。因此，受保护头文件或 harness 中会执行到的汇编语句以 `UNKNOWN` 结束，即使它是正确的（见“[CBMC 漏掉的检查](gate-cbmc.zh-Hans.md#cbmc-漏掉的检查)”一行）；在它之后找到的反例仍会报告，虽然计算时没有该语句的作用。可编辑代码不得使用汇编。`wp` 关卡没有这项检查：假设会列出每个汇编语句的位置。
- Lean C 以 C 的默认提升把可变参数函数的实参交给 CBMC，并在每个 `va_arg` 处检查调用者是否以该类型传入：CBMC 5.95.1 两者都不做，所以 `va_arg(list, float)` 在它看来正确（没有任何编译结果会这样读到该数），而正确的 `(float)va_arg(list, double)` 却被报告。不报告：大小相同、且编译结果以相同寄存器传递的另一类型（`int` 读成 `unsigned`、`long` 读成指针、一个不含浮点数的 struct 读成另一个）。`va_list` 交给可能读取它的函数之后再次使用时为 `UNKNOWN`，因为编译结果中该列表已经前进，CBMC 中没有：请改为交出用 `va_copy()` 制作的副本。函数持有列表期间，该列表以另一个名称（指针、第二个参数）改变时也一样。同样为 `UNKNOWN` 的还有：在参数列表之后传递同时含有浮点数与其他成员的 struct 或没有名称的类型（请传递指针），以及把 `va_list` 当作普通指针使用。
- `INFINITY`、`HUGE_VAL`、`NAN` 与 `nan("")` 在 CBMC 读取的文本中具有编译结果的位；`nan("1")` 为 `UNKNOWN`。程序计算出的 NaN，或在运行时由 `float` 转换为 `double` 的 NaN，其符号与低位可能与编译结果不同；只有读取其字节或符号（`signbit`、`copysign`、打印出的 `-nan`）的程序才看得到，Lean C 不报告。使用可选的 `nan` 检查时，CBMC 5.95.1 也会报告 `x / INFINITY`，尽管结果是 0。

- 检查可编辑代码是否定义了 harness 定义的 CBMC 检查只覆盖 verify 单元（vacuity 单元是同样的可编辑代码）。定义在同一文件同一行的成对定义（例如同一段受保护头文件文本）按含义比较（见上文“[共享定义](gate-cbmc.zh-Hans.md#共享定义cbmcc)”）。未比较的情形：只有原生驱动程序调用、位于 harness 未包含的受保护头文件中的 `inline` 函数，且包含它的文件所定义的类型会改变其含义。不会被发现的情形：可编辑代码经由类型转换写入已批准的 `const` 对象。这是未定义行为，CBMC 执行该写入而不报告，测试只有在实际执行该写入时才会显示出来。

## `inductive` 关卡

- `VERIFIED_INDUCTIVE` 相对于按原样编写的受保护 inductive harness：它涵盖其 `main()` 每条路径最多一次 claimed 调用的执行，且只针对强制检查类别与 harness 断言。harness 的 `LEANC_ASSUME` 是被覆盖状态的上界；声明的初始值、最后一个 `LEANC_ASSUME` 之前或第一次 claimed 调用之后的写入、包住断言的分支以及 helper 函数会进一步缩小它们，且不报告。断言弱，结论就弱：`examples/inductive_sponge` 只断言 `rc == SPONGE_OK` 与 `s->fill < SPONGE_RATE`，所以默默只吸收长输入一部分的代码在那里不会被发现。
- `inductive` 关卡的已知缺口：离开成员数组但仍在同一对象内的访问，如果程序经由存在内存、整数、静态变量或地址被取用的变量中的指针，经由转成 struct 指针（或同一变量的另一个值如此转换）的指针，经由函数指针或可变参数传递的指针，或在含复合字面量的表达式中读写元素，就不会被报告；经由函数指针调用的库函数，以及经由程序当作数字改动（在 union 中）的指针的库函数调用也一样；经由存在内存中的指针调用 `strcat` 与 `strncat` 以外的库函数时，若程序把它当作 struct 指针读取，或也存有一个由别的东西（整个 struct 的字节、union 的另一个成员）做出、指向同一数组的指针，或调用由数组的末端开始而另一个存起来的指针也指向该处，也不会被报告；由表格的一行走到另一行、经指针到达、长度为 `[]`、`[0]` 或 `[1]` 的 struct 最后一个数组的末端、离开不是数组的成员的访问（`memcpy(&p->count, s, 8)`）也一样（有界的 `cbmc` 关卡有同样的缺口；`s.a[i]`、`p->a[i]`、`*(p->a + i)`、`q = p->a; q[i]` 与库调用会被检查，经由形参或函数返回值也一样）。

  调用含循环的 CBMC 函数库模型（`strlen`、`strcmp`、`strncmp`、`strcasecmp`、`strncasecmp`、`strcpy`、`strncpy`、`strcat`、`strncat`、`strchr`、`strrchr`）会使循环契约的写入集检查失败，因此这样的代码永远无法通过该关卡（不完备，但永远不是错误的通过）。
- `inductive` 关卡的修复规则（`CONTRACTS_ONLY_ROUND`、`INDUCTIVE_CODE_EDIT`）只限制修复代理：人写的、在大尺寸下放弃正确性的代码，在弱 harness 下仍可能得到 `VERIFIED_INDUCTIVE`；而使该关卡通过的正确代码修正必须由人来套用。

## Frama-C/WP

- `PROVED` 只相对于已批准的 ACSL 契约成立，且以 WP 的内存与机器模型为前提。`assumptions` 列出 Frama-C 性质报告中未经证明就采用的内容：受保护头文件里的每个公理列出名称，每条 admit 子句与没有函数体的函数的每条契约子句完整列出，另外列出它们导入的每个 Why3 模块的名称（`import why3: ...`；该报告不含这些模块的公理），以及所有内联汇编的位置（Frama-C 认为它只改变其列出的输出，即使带有 `"memory"` clobber）；来自 Frama-C 自己头文件的只列函数名与公理数量（全部内容在 `wp` 阶段的 `details.assumed_properties`）。在这份清单之前，先写明 Lean C 自己对 WP 的更正所 admit 的唯一一条子句（被取地址的局部变量在调用之前不是对象）。没有时写明 `none`，无法列出时也会说明；判定不受影响。

  受保护头文件中的递归逻辑定义与 inductive 谓词不在该报告中。在那里声明、但既没有定义也没有 `reads` 子句的谓词或逻辑函数也不在其中：WP 认为它与指针参数所指的内存无关，因此前置条件 `sorted(a, n)` 在函数写入 `a` 之后仍被当成成立。Frama-C 对这种声明给出警告时，关卡会拒绝证明，但它并不是对每一个都警告。`assumptions` 也会重复 Frama-C 没有使证明作废的警告，相同文字只列一次并附上它指出的每一行，并写明 WP 从不证明的子句（`\from`、`allocates`、`frees`、不变量）。

- WP（Frama-C）以自带的 C 库头文件代替 clang 编译的系统头文件，而库宏展开成的内容与库所声明的类型都不参与比较，项目写到的枚举常量与枚举类型除外。两边都定义的约 2,250 个整数常量中，有 38 个在 Frama-C 33.0 的头文件与 glibc 2.39 中的值不同，例如 `SOMAXCONN`（128 与 4096）、`NGROUPS_MAX`（8 与 65536）、`IOV_MAX`（255 与 1024）、`LOGIN_NAME_MAX`（8 与 256）、`CRNCYSTR`（262144 与 262159）、`IEXTEN`，以及 `RLIMIT_*`、`RTLD_*` 与 `NL_*` 名称。索引取决于其中之一的程序，可能在原生执行时越界写入却仍为 `PROVED`（以 `SOMAXCONN` 测得）。两边都声明的 170 个类型名称中，有 13 个整数类型的宽度或有无符号不同：`clock_t`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`blksize_t`、`suseconds_t`、`key_t`、`char32_t`、`fexcept_t`、`regoff_t`、`reg_errcode_t` 与 `nl_item`（`clock_t` 在 Frama-C 中是 32 位无符号类型，在 glibc 中是 64 位有符号类型）。

  依赖其中之一的程序，不论是直接写出名称、经由 `tv_usec` 之类的成员，还是经由函数的返回值，都可能在原生执行时越界写入却仍为 `PROVED`（以 `clock_t` 与 `ino_t` 测得）。没有以 `sizeof`、`_Alignof` 或 `offsetof` 写出的大小也不比较。
- 比以前更严格：有些原本可以是 `PROVED` 的诚实规格现在是 `TOOL_ERROR`。已测量：

  - 受保护头文件只在 `#ifdef __GNUC__` 或 `__clang__` 下定义属性或 `__builtin_expect`，且代码用到它（Frama-C 的预处理器两者都不定义；这里没有 `cbmc` 关卡那样的编译结果比较）；
  - 按 `__FRAMAC__` 选择的分支；
  - 项目代码中的 `__FILE__`、`__TIME__` 或 `#pragma region`；
  - 在严格的 `-std=c17` 下，头文件自带 `#ifndef M_PI` 或 `#ifndef PATH_MAX` 定义（此时只有 Frama-C 的库定义该宏）；
  - 在包含用到该名称的系统头文件之前，`#define` 了 `min`、`max`、`abs`、`NULL` 或 `__STDC_LIMIT_MACROS` 之类的名称；
  - `compile.defines` 中有系统头文件会读取的名称，例如 `_FORTIFY_SOURCE`、`_REENTRANT` 或 `__STDC_LIMIT_MACROS`；
  - 项目文件中的 `#pragma pop_macro`；
  - 在把枚举用作类型的源文件中，只在 Frama-C 的头文件里才是枚举常量的库常量（`FE_TONEAREST`；请写 `(int)FE_TONEAREST`）；
  - 在 Frama-C 的头文件中是另一个值的库枚举常量（`IPPROTO_MAX`、`PTHREAD_MUTEX_DEFAULT`、`CODESET`、`RADIXCHAR`、`THOUSEP`、`FTW_DP`、`FTW_NS`、`FTW_SL`），以及 glibc 给了它负常量时的 `reg_errcode_t`；
  - 在枚举只用来定义常量的源文件中，契约只在宏把 `enum` 一词拼接出来之后、或经由只有 Frama-C 的头文件才声明的类型名（`c17` 下的 `idtype_t`）提到枚举类型；
  - 文本取决于编译器的契约，例如用到按编译器定义的宏；
  - 不是 UTF-8 的字符串字面量；
  - Frama-C 以不同大小声明的库类型的 `sizeof`（`va_list`、`FILE`、`fpos_t`、`struct stat`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`clock_t`、`jmp_buf`、`sigset_t`、`siginfo_t`、`struct sigaction`、`struct msghdr`、`struct sockaddr_in`、`struct termios`、`struct rusage`、`struct utsname`、`struct group`、`pthread_mutex_t`、`pthread_cond_t`、`pthread_attr_t`、`sem_t`、`regex_t`、`fenv_t`、`max_align_t`）、带 `mode` 属性的类型与变长数组的 `sizeof`；
  - 以及使用 `<stdatomic.h>` 操作的源文件（其宏只在两个库之一中写出 `sizeof`）。
- Frama-C 的预处理命令只在 Frama-C 33.0 上测量过；不替换 `%args` 的版本会让 gcc 因这个字面参数而失败（`ERROR`）。

## 头文件、宏与编译器选项

- 宏比较只看按名称使用的预定义宏。用记号拼接（`##`）拼出的预定义宏名，以及两边工具中由系统头文件定义且取值不同的宏（例如 `M_PI`：glibc 在 `-std=gnu11` 下定义它，在 `-std=c17` 下不定义），都不在该比较之内。`cbmc` 与 `wp` 关卡的程序文本比较会看到不同的代码。
- 规格校验器对 `compile.flags` 的检查是一份拒绝清单，而不是允许清单。只有 `cbmc` 关卡仅接受其清单上的选项（见 [`compile.flags` 一行](gate-integrity.zh-Hans.md#compileflags)）。
- 受保护头文件不受可编辑代码规则约束。对 CBMC，程序文本比较会拒绝自身文本随工具变化、或其宏改变了系统头文件的头文件或 harness，除非 clang 把两份文本编译成相同的代码。它不比较快照之外的文本（系统头文件、以绝对路径给出的包含目录），所以 harness 若只在 clang 不成立的条件下包含某个系统头文件，仍会在不被察觉的情况下进入它。编译出的代码也不会显示差异中的每一种未定义行为（常量初始化式中的溢出、在所属块之后使用的复合字面量）。`wp` 关卡同样拒绝这样的头文件（见「[程序文本与大小常量（WP）](gate-wp.zh-Hans.md#程序文本与大小常量wp)」）。仍未解决：CBMC 不应用的包含搜索选项（`-iquote`、`-isystem`、`-idirafter`）可能让 gcc 找到系统头文件，而 clang 跳过它已进入过的项目头文件；以项目之外的绝对路径给出的包含目录在沙箱中不可见，因此包括 clang 在内的每个工具都在没有它的情况下读取文件。受保护头文件中的 `#pragma CPROVER` 行会关闭 CBMC 自己的检查，在 `cbmc` 与 `inductive` 关卡中为 `ERROR`。
- 比以前更严格：文本随工具变化、且 clang 不能把两份文本编译成相同代码的诚实代码也会被拒绝。已测量，以下每种情况以前是 `VERIFIED_BOUNDED`，现在是 `UNKNOWN`：把 `__LINE__` 当作值使用的宏写成跨多行的调用（gcc 给出第一行的行号，clang 给出最后一行的）；受保护头文件按编译器宏或标准宏选择不同的代码（`__GNUC__ >= 5` 时用 `__builtin_add_overflow`，`__STRICT_ANSI__` 下换用 `typeof` 的写法），在 `#ifdef __CPROVER__` 下调用 `__CPROVER_assert`，或在 `-O2` 构建中于 `#ifdef __OPTIMIZE__` 下声明属性；可编辑代码中的 `<stdatomic.h>` 操作、`FLT_ROUNDS`，以及 `-O2` 下的 `htonl` / `ntohl`；受保护头文件中的 `__TIME__`；规格定义 `NDEBUG` 时可编辑代码中的 `assert`；harness 中的 `#line`。

  编译器检测只选择标注的头文件，对“[程序文本（CBMC）](gate-cbmc.zh-Hans.md#程序文本cbmc)”一行列出的八种优化提示，以及不改变 clang 代码的标注（`fallthrough`、`access`、写在头文件本身的可空性标注）可以通过。会改变代码的标注（`pure`、`nonnull`、`aligned`）若只有一个工具得到，就会被拒绝；[词语一行](gate-integrity.zh-Hans.md#两个前端读法不同的词)所拒绝的标注（如 `_Nonnull`）在可编辑代码中同样被拒绝。clang 自称 gcc 4.2，因此请检测两个工具回答相同的 `__has_attribute(pure)`，不要检测编译器版本。项目文件写出非 `static` 的 `inline` 函数的单元，任何差异都会被拒绝。请让头文件对两个编译器给出相同的代码，或去掉该检测。

- 栈帧大小检查以 `-O0` 度量每个函数。较高 `-O` 下的内联可能合并栈帧，调用链的总深度也不检查。受保护头文件若依 `__OPTIMIZE__` 选择函数体，度量的是 `-O0` 下的版本（可编辑代码不能使用 `__OPTIMIZE__`）。受保护头文件若把自己标为系统头文件（`#pragma GCC system_header`，或标志为 3 的 linemarker），会像以前一样隐藏自身的 VLA 警告；受保护头文件中的诊断 pragma 也能关闭之后代码的 VLA 警告，此时栈帧检查只看得到 `-O0` 下生成的函数中的 VLA。

## 函数与对象的名称

- 受保护头文件中具有外部链接的文件作用域声明允许可编辑代码定义并调用该名字，除非 Lean C 把它识别为库名字。Lean C 识别：它的 C 库列表、ISO C17、CBMC 5.95.1 有模型的函数、harness、inductive harness、测试驱动程序或可编辑单元的系统头文件声明的名字（语言标准与 CBMC 的 gnu 模式）、clang 认识的 C 库内建函数（在该单元中，以及在 gnu 模式下对受保护头文件声明的每个名字），CBMC 5.95.1 的模型内部定义并调用的两个辅助函数，以及 glibc 2.39 头文件声明（对 clang 和 gcc 使用 `_GNU_SOURCE`，以及对 clang 使用 C11 之前的 X/Open 模式）或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以默认符号版本导出的 3,011 个名字的固定列表（导出视图增加了 164 个名字，其中有 `capset`、`ruserpass`、`pivot_root` 和 `h_errlist`；它们只以较旧符号版本导出的名字不在列表中）。不在任何这些列表中的函数不会被识别：没有任何文件包含的其他库的函数，即使 `compile.flags` 用 `-l` 链接了该库（Lean C 不读取 `-l` 库导出的名字）。这是信任规则，而不是规则缺陷：harness 就是规格，受保护头文件声明了一个任何列表都不认识的名字，它就成为项目 API。

  实测：受保护头文件声明 zlib 的 `crc32` 原型（没有文件包含 `<zlib.h>`），harness 以 `crc32` 作为 oracle，可编辑代码以与目标函数相同的错误定义 `crc32`，结果为 `VERIFIED_BOUNDED`（实测；main 结果相同）。当固定列表只含 clang 的视图时（clang 18 看不到 glibc 的 `_Float128` 函数），以 glibc 的 `ilogbf128` 或 `strfromf128` 作为 oracle 的同样结构也得到 `VERIFIED_BOUNDED`；现在为 `SYMBOL_OVERRIDE`。目标函数也受这些列表约束，所以名字不在任何列表中的目标函数（例如 `crc32`）仍然被接受。
- CBMC 列表固定为 CBMC 5.95.1，glibc 列表固定为 glibc 2.39 的头文件（233 个公开的 libc6-dev 头文件，包括 `gnu/libc-version.h`，各自以三种视图单独编译：clang `-std=gnu17 -D_GNU_SOURCE`；gcc `-std=gnu17 -D_GNU_SOURCE -E` 的输出再由 clang 解析，它增加 141 个 `_Float128` 函数，例如 `ilogbf128` 和 `strtof128`；clang `-std=gnu99 -D_XOPEN_SOURCE=600`，它增加 `gets` 和 `bsd_signal`。`regexp.h`、`sys/elf.h` 和 `sys/vm86.h` 在 x86-64 上在任何视图中都不能单独编译）。不在这个列表中的头文件不扫描，视图未定义的特性宏之后的声明也不扫描（例如 `re_comp` 和 `re_exec`，glibc 只在 `_REGEX_RE_COMP` 下声明它们；两者现在经由导出视图在列表中）。其他语言模式和特性宏不扫描；在本机上，`-std=c89`、`-std=c99`、`-std=c17`、`-std=c99 -D_POSIX_C_SOURCE=1` 和 `-std=gnu17 -D_XOPEN_SOURCE=700` 都没有在这些视图之外增加名字。名字取自每个头文件的整个翻译单元，因此有一个名字来自 Linux 内核头文件（`seqbuf_dump`，`<linux/soundcard.h>`）。

  测试从已安装的 cbmc 和本机头文件重新生成这两个列表，版本不同时失败。gnu 模式的视图使用带 CBMC 标准（`-std=gnuNN`）的 clang，而不是 gcc 或 `cbmc --preprocess`。因此，harness 或 inductive harness 中位于 `__clang__` 或 `__GNUC__` 条件之下、gcc 会进入而两个 clang 视图都跳过的系统 `#include` 不会增加任何库名字：可编辑代码就可以定义该头文件声明的名字，harness 比较的是可编辑代码与它自己（两种 harness 都实测过：`cbmc` 与 `inductive` 关卡通过，结果是 `VERIFIED_INDUCTIVE`）。单元内建函数的事实取决于 `compile.flags`（`-fno-builtin`、`-ffreestanding`）以及严格或 gnu 的 `-std`；ISO C17 列表、glibc 列表和 gnu 模式探测与它们无关。
- 比以前更严格：外部函数或对象（包括目标函数）不能再使用库名字，即使受保护头文件声明了它。目标函数失去豁免，是因为受信任的代码按名字调用库函数：CBMC 5.95.1 的库模型相互调用（`exp2` 调用 `pow`，`copysign` 调用 `fabs`，舍入函数调用 `fabs` 和 `fegetround`），而 glibc 的头文件会给定义了 `__OPTIMIZE__` 的 harness 提供内联函数体（`atof` 调用 `strtod`）。因此名为 `pow`、`fabs` 或 `strtod` 的目标函数会在 harness 用来比较它的 oracle 内部运行，这样的项目在目标函数有错误时得到 `VERIFIED_BOUNDED`（实测；main 对这三个名字结果相同）；现在它们以 `SYMBOL_OVERRIDE` 使完整性失败。这条规则覆盖所有库名字，而不只是模型调用的名字，所以即使 harness 从不调用 `exp2`，名为 `pow` 的目标函数也会失败。这包括 ISO C17 名字、clang 的 gnu 模式内建函数（`index`、`bzero` 等）、gnu 模式系统头文件声明的名字，以及 3,011 个 glibc 名字，其中有许多普通单词，例如 `send`、`recv`、`link`、`error`、`pause`、`select`、`poll`、`wait`、`stat`、`access`、`sync`、`times`、`glob` 和 `index`。

  可编辑代码定义这样的名字为 `SYMBOL_OVERRIDE`；调用这样的名字为 `DANGEROUS_IMPORT`（除非它在允许清单中），即使 harness 和测试驱动程序定义了它。两种情况下完整性都是 `FAIL`，运行以 `STATIC_ANALYSIS_WARNING`、退出码 11 结束。没有受保护头文件声明的名字可以在可编辑文件中改名或改为 `static`。受保护头文件声明的名字不能改为 `static`（clang 拒绝在头文件的外部声明之后出现 `static` 定义），因此必须在受保护头文件、harness 和测试驱动程序中改名，并重新批准 spec（`leanc spec approve`）；消息会这样说明，只能编辑可编辑文件的修复循环无法修复它。

  调用受保护头文件只给出原型的库函数（例如 `strncasecmp`）为 `DANGEROUS_IMPORT`（除非它在允许清单中）；不修改受保护文件时，唯一的修复是改为调用允许的函数。通过受保护头文件的宏或 `static inline` 辅助函数调用也可以，但这会修改受保护头文件并需要重新批准。受保护头文件声明、harness 和测试驱动程序定义的保留名字钩子（例如 `void __flog_trace(int);`），在可编辑代码调用它时为 `DANGEROUS_IMPORT`；在 main 上它能通过（实测：main 上为 `VERIFIED_BOUNDED`，现在为 `STATIC_ANALYSIS_WARNING`）。使用库名字的目标函数为 `SYMBOL_OVERRIDE`，修复同样是在 spec、受保护头文件、harness 和测试驱动程序中给目标函数改名，并需要重新批准。
- 比以前更严格：只由受保护头文件声明的导入（项目 API），或受保护头文件自己的宏或 `static inline` 辅助函数调用、且不因其他理由是库名字的保留名字（不论在哪里声明，或完全没有声明），必须由另一个可编辑文件或每个原生驱动程序（`tests.driver`、`lean.vectors.driver`）定义；否则为 `DANGEROUS_IMPORT`，因为原生程序会从项目从未指定的系统库取得这个名字。实测：可编辑代码使用的受保护头文件宏 `#define FLOG_NOTE(m) ((void)__libc_system(m))` 以前在 sanitizer 关卡中执行了它的 shell 命令，结果为 `UNKNOWN`（退出码 20）；现在完整性以 `DANGEROUS_IMPORT` 失败，sanitizer 关卡不运行；把 `__libc_system` 的原型从头文件移到可编辑代码中，结果相同。

  受保护头文件声明的 `xdr_int`（sanitizer 运行时以弱拦截函数定义、任何列表都不认识的名字），可编辑代码调用它而项目中没有人定义它，以前能通过完整性，现在为 `DANGEROUS_IMPORT`；受保护头文件给出原型、可编辑代码调用的 libc 的 `capset` 和 `ruserpass` 现在是库名字（`DANGEROUS_IMPORT`，退出码 11，而不是 `UNKNOWN`，退出码 20）。harness 和测试驱动程序定义的钩子（例如通过头文件宏调用的保留名字 `__proj_trace`）仍然通过。没有原生驱动程序的 spec 不受影响。这条规则检查 spec 指定的每个驱动程序，即使 `gates` 不含构建它的关卡：`gates: [compile, static_analysis, cbmc]` 的 spec，harness 定义了受保护头文件声明、可编辑代码调用的名字而测试驱动程序没有定义，以前为 `VERIFIED_BOUNDED`，现在为 `DANGEROUS_IMPORT`，只有受保护头文件的代码调用的保留名字也一样；修复是在驱动程序中也定义这个名字，或删去 `tests` 块，两者都需要重新批准。

  代价：用 `-l` 链接外部库、其受保护头文件自己重新声明该库的函数（而不是包含该库的头文件）、可编辑代码直接调用这些函数的 spec，现在会失败；使用该库自己的头文件时，这样的调用以前就已是 `DANGEROUS_IMPORT`。
- 受保护头文件宏指名的库对象（`#define F optarg`）仍然被接受：这是已批准头文件自己对库对象的使用。可编辑代码只经由受保护头文件自己的宏或 `static inline` 代码到达的非库、非保留名字（函数或对象）也仍然被接受，不需要原生定义（它不是上文意义上的项目 API）；只有这样到达的保留名字需要驱动程序的定义。受保护头文件既声明又从宏调用的名字属于第二类。
- sanitizer 插桩的测试二进制文件本身定义了任何列表都不认识的非保留名字（sanitizer 运行时的弱拦截函数，例如 `cfree` 和 30 个 `xdr_*` 名字、运行时内部函数，以及 `_end`、`_init`、`data_start` 等 crt 和链接器符号）；库导出列表无法覆盖它们，所以上面的原生驱动程序规则要求定义证据。这个证据是驱动程序的目标文件，而不是链接结果：对 sanitizer 运行时也以弱符号定义的名字（`xdr_int`），驱动程序的弱定义在链接时输给运行时；链接器自己赋值的名字（`_end`）即使驱动程序定义了也不属于驱动程序；两者都算作已定义（实测：完整性通过；调用这样的 `xdr_int` 的测试会失败，但与名为 `_end` 的驱动程序对象比较的测试读到的是 0 而不是驱动程序的值，所以返回 0 的错误代码会通过）。没有测试失败时关卡通过，并在 `details["driver_bindings"]["replaced"]` 中列出它们。
- 受保护头文件的宏或 `static inline` 辅助函数调用某个函数或读取某个库对象时，可编辑代码可以通过该宏或辅助函数使用它。头文件宏体中的对象名字无需任何调用证据即被接受（例如 `#define NOCASE_FIELD optarg`），经由头文件宏传给可编辑宏时也一样，除非可编辑文本自己声明了该名字。
- 头文件内部的类对象别名（`#define CMP strcasecmp` 再 `CMP(...)`），或头文件中函数名与其 `(` 之间的换行或注释，不算作头文件调用。使用这种宏的可编辑代码会以 `DANGEROUS_IMPORT` 被拒绝。
- 经由系统宏到达的库对象不算作头文件代码（glibc 的 `#define stdin stdin` 使 `stdin` 来自系统宏）。`stderr` 和 `stdout` 在导入允许清单中，因此可编辑代码使用的受保护头文件宏（如 `#define NOCASE_LOG(m) fprintf(stderr, "%s\n", (m))`）可以通过。`stdin` 不在其中：读取 `stdin` 的受保护头文件宏或受保护的 `static inline` 辅助函数，会使使用它的可编辑代码在完整性关卡以 `DANGEROUS_IMPORT` `'stdin'` 失败，尽管它在 main 上通过完整性关卡。这是已知的误报失败。

## 大小、时间与无法构建的驱动程序

- CBMC、`goto-cc` 或 `goto-instrument` 的单次输出（符号表、反例路径，后者不计 JSON 的缩进）大于 256 MiB 时为 `ERROR`（`TOOL_ERROR`，退出码 30），大于 512 MiB 的 clang JSON AST 也一样。由于 clang 对每一层都缩进，AST 的大小随表达式嵌套深度呈二次增长：一个包含约一千个以上连锁运算符的表达式就会超过上限。请拆分这样的表达式。
- 完整性关卡对每个可编辑单元运行三次 clang，对 harness 四次，对 inductive harness 四次，对测试驱动程序两次，受保护头文件声明了函数或对象时再运行一次探测：只有一个可编辑文件、没有 inductive harness 的项目共十次。每个不同的原生驱动程序再加一次 clang 编译和一次 `nm` 运行（只有测试驱动程序时为两次，另有单独的 Lean 向量驱动程序时为四次）；编译驱动程序的时限为 `compile.timeout_s`，sanitizer 关卡与 Lean 向量链接这个目标文件。两者各自只用已批准文件再编译一次驱动程序，两个目标文件不同时（`__TIME__`）共编译三次。包含大型系统头文件（`<immintrin.h>` 产生 165 MB 的 AST）的 harness 或单元需要数秒，而不是不到一秒。
- 配置了的 harness 或测试驱动程序无法预处理时，完整性关卡为 `ERROR`，即使本次运行的关卡不使用它。原生驱动程序（`tests.driver`、`lean.vectors.driver`）无法用 sanitizer 构建的选项编译时，完整性关卡也为 `ERROR`（退出码 30），即使本次运行的关卡不构建它；以前这样的驱动程序只会使 sanitizer 或 Lean 构建失败。
