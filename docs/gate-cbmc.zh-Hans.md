# `cbmc` 关卡：运行、harness 与重放

[README](../README.zh-Hans.md) · [English](gate-cbmc.md) · **简体中文** · [繁體中文](gate-cbmc.zh-Hant.md)

`cbmc` 关卡让模型检查器 CBMC 在循环界限内探索已批准 harness 的每一次执行。本页说明有哪些 CBMC 运行、需要多久，harness 应该怎样写，Lean C 如何确保 CBMC 与编译器读到相同的文本，以及如何在编译后的程序上再试一次结果。CBMC 与编译器计算不同之处见[另一页](gate-cbmc-c-code.zh-Hans.md)。

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](limitations.zh-Hans.md)中。它们都不会把失败变成成功。

每一节原本是同一张表格中的一行，所以文中把各节称为“行”；链接指出所指的是哪一节。

目录：

- [运行、界限与时间](#运行界限与时间)
  - [自循环（CBMC）](#自循环cbmc)
  - [循环界限（CBMC）](#循环界限cbmc)
  - [时限（`cbmc`、`inductive`）](#时限cbmcinductive)
  - [第二个 SAT 求解器（`cbmc`、`inductive`）](#第二个-sat-求解器cbmcinductive)
  - [任意大小的堆块（`cbmc`）](#任意大小的堆块cbmc)
  - [长度不同的表（`cbmc`）](#长度不同的表cbmc)
  - [契约安全检查](#契约安全检查)
  - [CBMC 内部错误](#cbmc-内部错误)
- [harness 怎样写](#harness-怎样写)
  - [vacuity 构建（CBMC）](#vacuity-构建cbmc)
  - [未到达的代码（CBMC）](#未到达的代码cbmc)
  - [harness 如何报告失败（CBMC）](#harness-如何报告失败cbmc)
  - [结尾没有 `return` 的函数（CBMC）](#结尾没有-return-的函数cbmc)
  - [无函数体的函数（CBMC）](#无函数体的函数cbmc)
  - [未声明的函数（CBMC）](#未声明的函数cbmc)
  - [隐式 int 声明、移位位数（CBMC）](#隐式-int-声明移位位数cbmc)
  - [会赋值的 harness 条件](#会赋值的-harness-条件)
- [Lean C 补上的检查](#lean-c-补上的检查)
  - [CBMC 漏掉的检查](#cbmc-漏掉的检查)
- [CBMC 与编译器读到相同的文本](#cbmc-与编译器读到相同的文本)
  - [进入的文件（CBMC）](#进入的文件cbmc)
  - [程序文本（CBMC）](#程序文本cbmc)
  - [共享定义（CBMC，C）](#共享定义cbmcc)
  - [CBMC 预处理选项（CBMC）](#cbmc-预处理选项cbmc)
  - [`#pragma CPROVER`（CBMC）](#pragma-cprovercbmc)
  - [`__CPROVER_` 名称（CBMC）](#__cprover_-名称cbmc)
- [在编译后的程序上再试一次](#在编译后的程序上再试一次)
  - [原生重放（CBMC）](#原生重放cbmc)
  - [CBMC 也必须有的运行（CBMC）](#cbmc-也必须有的运行cbmc)

## 运行、界限与时间

### 自循环（CBMC）

verify 与 vacuity 运行在 `--unwinding-assertions` 之后传入 `--no-self-loops-to-assumptions`。没有它时，CBMC 会把跳回自身的循环（`for (;;) {}`、`while (1);`、`L: goto L;`、`while (k > K) {}`）变成假设并丢弃到达它的路径，于是在允许的输入上原生会卡住的代码也会得到 `VERIFIED_BOUNDED`；有了它，这种循环会使展开断言失败（`INCONCLUSIVE`，状态 `UNKNOWN`）

### 循环界限（CBMC）

`verification.unwind` 是 CBMC 展开任何循环或递归的上限。许多循环几轮就结束，展开到上限只会花费时间与内存。verify 运行用掉 2.5 秒 CPU 时间、而且 CBMC 在界限处截断了某个循环时，Lean C 在它旁边寻找更小的界限：CBMC 不带性质检查运行，每个循环从一轮开始，只有展开断言失败的循环才放大界限，而且不超过已批准的界限（`unwind`，或该循环在 `unwindset` 中的条目）。之后该关卡的运行使用这些界限；若它们降低的循环不到被截断循环的一半、节省的轮数又不到五分之一，这次运行就继续，只有触及上限之后的运行或改写过的程序文本才使用它们。只有 CBMC 在同一次运行中证明没有循环需要更多轮时，成功才算数；否则以已批准的界限重新运行。这样找到的违反是真实的违反。若某个输入需要的轮数超过已批准的界限，这次运行不可能以成功结束；这时以其他循环的较小界限重新运行，可以更早找到错误。

判定的范围说明与 `details["loop_bounds"]` 列出这些界限。寻找最多用 2 秒加上旁边那次运行时间的五分之一；某次运行触及上限之后，再最多用 `timeout_s` 的十分之一。仍然触及上限的运行会指出被截断的循环与不够大的界限；还有更小的数字没试过时，也给出一个 `verification.unwindset` 条目作为例子（诊断 `loop-bounds`）。正确的数字要由你判断：`sort()` 的循环 0 最多跑 8 次时写 `{"sort.0": 9}`，`walk()` 最多自我调用 3 层时写 `{"walk": 3}`。两个文件各有一个 static 函数 `sort()` 时，CBMC 把第二个叫作 `sort$link1`，它的条目要用这个名称。触及上限的 vacuity 运行会以 `--slice-formula` 重新运行：它丢弃探针用不到的部分、保留每个假设；它的路径缺少输入，所以原生重放不使用它们

### 时限（`cbmc`、`inductive`）

`verification.timeout_s`（乘以 `--timeout-scale`）按 CPU 秒计，作用于这两个关卡的每一次工具运行，所以在繁忙的机器上等待其他程序不会耗掉它。墙钟仍会在四倍秒数后终止运行；关卡运行满 `timeout_s` 的八倍后不再有这段额外时间，之后的每次运行只有 `timeout_s` 秒墙钟时间。若某次运行触及时限时还有其他运行同时进行（`--jobs`），会先停下它们，让它以完整时限单独重跑一次，之后才报告 `TIMEOUT`。`TIMEOUT` 的消息会写明触及的是哪个时限，若时间花在 SAT 求解器上，也写明先缩小什么；另有一条诊断写明 CBMC 停在哪个阶段（[docs/spec-format.md](spec-format.md)）。其他关卡的 `timeout_s` 是墙钟时间。

### 第二个 SAT 求解器（`cbmc`、`inductive`）

CBMC 自己的 SAT 求解器（MiniSat）所需的时间取决于子句的顺序：同一个正确的程序可能只要十分之一秒，也可能要几分钟。某一次求解调用用掉的 CPU 时间超过 10 秒加上本次运行在该调用之前所用时间的 10 倍时，若装有 CaDiCaL（`LEANC_CADICAL`），它就与这次运行轮流进行：先暂停这次运行，让 CBMC 用 CaDiCaL 运行到用掉被暂停者两倍的 CPU 时间，再让被暂停的运行继续到用掉 CaDiCaL 两倍的时间，如此交替，直到其中一个给出回答。两者各有完整的时限，内存合计不超过 `memory_mb`。没有沙箱，或这次运行已占用超过 `memory_mb` 的五分之一时，不会暂停：它继续到 10 秒加上调用之前所用时间的 40 倍，然后被停下，改用 CaDiCaL 在剩下的时限内重跑。

`timeout_s` 不超过 10 时从不切换。只有 CBMC 正常结束、求解器的每个回答都带有相应的退出码（CBMC 自己不检查），并且回答没有否认另一次运行已经找到的解时，回答才算数。没有得到这样的回答时，由使用 CBMC 自己求解器的运行决定，与没有 CaDiCaL 时相同（被停下的会以完整时限重新开始）；所以一次 `TIMEOUT` 最多要花两倍的时间，需要单独重跑时（见[上一行](#时限cbmcinductive)）再加倍。`details.solver` 写明每次运行由哪个求解器回答，假设中列出由 CaDiCaL 回答的运行。两个求解器判定的是同一个公式，但反例可能显示不同的值。CaDiCaL 会把找到的每个解代回公式核对；两个求解器的“无解”都没有东西来核对

### 任意大小的堆块（`cbmc`）

运行时才知道大小的块（`malloc(n * sizeof *p)`、`malloc(strlen(s) + 1)`、倍增的 `realloc`）使 CBMC 的内存用量随访问次数的平方增长：把五个值放进会增长的数组用了 3.4 GB，把一行文字拆成复制的单词超过 4 GB。这类程序的第一次运行，或之后取代它给出结论的运行（精确的写入、指针检查），用掉 5 秒 CPU 时间或用尽内存时，Lean C 让 CBMC 找出实际出现的大小，再以每种大小各一个块验证该程序（分别为 0.4 GB 与 1 GB）。同一次运行中的检查证明没有其他大小；检查不成立、有大小超过 125 字节，或这次运行超过 40 秒时，再以任意大小的块与完整的限制运行。

第一次运行中 CBMC 处理数组不到 1 秒，或大小很多时，先这样运行；若时间或内存用尽，每种大小各一个块的运行也得到完整的限制。以 `sizeof` 测量含指针的类型，且既不调用 `realloc` 也不调用 `memcpy`、`memset` 一类函数的程序，只有这时才改用每种大小各一个块。某次运行找到的较小循环界限（“[循环界限](#循环界限cbmc)”一行）在下一次运行中先试，那次运行必须自己证明它们，如同必须自己证明大小的清单。三种给出结论的运行中，每一种的所有尝试连同寻找，用 CBMC 自己的求解器最多花四倍 `timeout_s` 加 55 秒的 CPU 时间；CaDiCaL 轮流运行的时间另计，最多同样多。`details.notes` 列出这些大小。

### 长度不同的表（`cbmc`）

同一个函数填写两张表时（`reset(team->slots, few); reset(all, count);`），CBMC 也会走较短那张表末尾之后的各轮。该表位于结构体内时，那里的每次写入都使公式乘以成员的个数：结构体内两条记录、另一张表七条时，关卡用尽内存；五条时，所用时间是加入“跨成员写入”检查（它列出每个被改变的字节）之前的 6 到 12 倍。现在 Lean C 在每个可能到达那里的写入处断言它从对象之内开始，断言失败之后 CBMC 不再继续（两个程序都只需几秒）。只有写入本来就是错误时该断言才失败：`a store behind the end of the object that the pointer points into`

### 契约安全检查

`contract.safety` 中的检查会加入 CBMC 的属性检查；规格哈希不变

### CBMC 内部错误

不变式违规报告为 `TOOL_ERROR`（“CBMC internal error”），并附带 File/Condition/Reason 摘录，而不是内存不足提示

## harness 怎样写

### vacuity 构建（CBMC）

在任何 CBMC 运行之前，每个可编辑源文件和 harness 都在没有 `-DLEANC_VACUITY_CHECK` 的情况下预处理一次（`cbmc --preprocess`，使用 `SOURCE_DATE_EPOCH` 设为运行开始时读取的一次时钟值，因此该次运行的所有 CBMC 文本具有相同的 `__DATE__` 与 `__TIME__`，且 `__DATE__` 即构建日期；`__TIME__` 仍可能与编译关卡相差两者之间的秒数，而在编译关卡之前跨越午夜的运行会得到两个日期），之后若有 vacuity 运行，再在有该宏的情况下预处理一次。文本写入 `build/cbmc/verify/` 和 `build/cbmc/vacuity/`（`<path>.i`），verify、coverage 和 vacuity 运行只读取这些文件（由“[枚举、位域、union（CBMC）](gate-cbmc-c-code.zh-Hans.md#枚举位域unioncbmc)”一行转换的单元则读取该行所述的副本），因此无论 harness 从时钟或文件系统读取什么（例如对运行输出使用 `__has_include`），每次运行检查的都是被比较过的文本。

`cbmc --preprocess` 即使预处理器失败也以 0 退出，因此 stderr 上的 `PREPROCESSING ERROR` 行（`#include` 了不存在的文件、`#error`）、不是有效 UTF-8 的输出（例如字面量中的 Latin-1 字节 `é`：`.i` 文件保存的字节会与被编译的源文件不同）以及没有源文件本身 linemarker 的输出，同样是 `ERROR`（`TOOL_ERROR`）。CBMC 自带的函数库模型以 CBMC 的默认设置预处理：`compile.flags` 与 `compile.defines` 中的 `-D` 和 `-I` 只作用于项目的代码，因此模型看不到对它所检查的宏的 `-D`（例如 `MAP_UNINITIALIZED`，`mmap` 模型把它当作 0），也看不到 `-I` 用来取代系统头文件的头文件。

把代码位置上的每个 `LEANC_REACH` 展开（同一行上的 `__CPROVER_assert(0, "leanc_reach:" "label")`，字符串字面量内的文本不算，经由 `.` 或 `->` 调用的也不算）替换为 `((void)0)` 之后，一个单元的两份文本必须完全相同。否则关卡为 `ERROR`（`TOOL_ERROR`），且不启动任何 CBMC 运行：直接或通过字符串化探针依据 `LEANC_VACUITY_CHECK` 分支的 harness，会显示到达探针的是另一个程序，而不是被验证的程序。vacuity 文本中的每个这样的位置，都需要在它的文件、行和标签上有一个属于它自己的已报告探针（CBMC 丢弃的代码里通过别名写的探针不会被报告）；没有的位置即为 vacuous harness（`INCONCLUSIVE`，状态 `UNKNOWN`）。vacuity 运行只判定探针（以 `cbmc --show-properties` 列出、以 `--property` 选取），不会再证明一次其他断言；列表无法读取，或 CBMC 对某个选取的探针没有给出结果或无法判定时为 `ERROR`

### 未到达的代码（CBMC）

该关卡通过时，一次 `cbmc --cover location` 运行会在验证假设中列出没有任何执行到达的代码：可编辑源文件与 harness 文件中（至少）从未进入的函数与含有从未到达的代码的行。它只在一种情况下改变判定：如果它显示没有任何执行进入 `target.function`，就没有验证到这个函数的任何内容，该关卡为 `INCONCLUSIVE`（`UNKNOWN`），并列出 harness 会到达的可编辑函数。`main()` 根本无法调用目标时也一样，且不需要这次运行；只由另一个可编辑函数调用的目标算是有进入，另一个文件里同名的 `static` 函数则不是目标。没有答案时，假设中会写明不知道 harness 是否进入目标。位于这种 harness 行上的断言只是因为没有执行去计算它才成立，而关卡仍会通过：这不是拒绝的理由，因为正确的函数可能从不走这条路径（界限排除了所有错误时的 `if (rc != OK) assert(out == NULL)`），而证明某一行不可到达，CBMC 所需的时间可能超过整个验证。

必须到达的分支请放入 `LEANC_REACH`。每一行只看其中最先的代码，因此写在一行上的 `if (rc != OK) assert(out == NULL);` 不会列出。同样不会列出：阻断所有路径的假设之后的代码、与函数右花括号同在一行的代码、没有任何地方引用的 static 函数、带有 `__CPROVER_HIDE` 标签的函数、头文件中的断言、`p` 从不成立的蕴含式 `assert(!p || q)`。该运行的时限为 verify 运行所用的 CPU 时间（至少 3 秒）；verify 运行动用过第二个 SAT 求解器时为完整时限；失败或被中止时，报告写明 `not determined`。`verification.coverage: true` 让它使用完整时限，并加上覆盖率表

### harness 如何报告失败（CBMC）

CBMC 在 `abort()`、`exit()` 与 `_Exit()` 处不出声地结束路径，也不理会 `main()` 返回什么，所以像测试驱动程序那样报告错误结果的 harness 会让一切都通过验证。Lean C 把以下情况当作不成立的主张：`abort()`、传给 `exit()` 与 `_Exit()` 的非 0 状态、`main()` 返回的非 0 值，在受保护头文件的辅助函数或宏中也一样；它们和失败的 `assert` 一样是反例。要排除某个输入，包括 `malloc` 失败之后（`malloc_may_fail: true`），请以 `exit(0)` 或 `return 0` 结束，或使用 `LEANC_ASSUME`。指向这三个函数的指针会被拒绝（`UNKNOWN`），因为 CBMC 不会报告经由它的调用。

打印不是主张：对只会打印的 harness，只有它所执行的代码的内存与算术检查算数，报告假设（`inductive` 关卡的也一样）中列出检查类别的那一行会写明错误的结果不会被报告（连这类检查都没有时为 `UNKNOWN`）。项目文件定义 `NDEBUG` 时，会在有与没有它的情况下各读一次 harness：harness 的某一行，或它会执行到的受保护头文件函数的某一行因此不同时为 `UNKNOWN`（少的是直接写在 `main()` 里的 `assert()` 时为 `TOOL_ERROR`），因为那里的 `assert()` 什么也不检查。`inductive` 关卡以同样方式检查最后的 `return` 的值；`exit` 等函数在那里仍是 `ERROR`

### 结尾没有 `return` 的函数（CBMC）

有返回值的函数，若有执行到达它的右花括号而没有 `return`（忘了 0 的 `sign()`、没有 `default` 的 `switch`），调用就得不到值：CBMC 取任意值，编译后的程序取寄存器里刚好有的值，而 UBSan 与 clang 的警告都不会报告每一种情况。由 CBMC 在右花括号处（`main()` 的除外）以及没有值的 `return;`（`-Wno-return-type` 允许它）处判定，范围是源文件、受保护头文件与 harness：关卡为 `UNKNOWN`，并写明函数与行号。请让每条路径都返回值，或让 harness 假设不会走那条路径

### 无函数体的函数（CBMC）

允许：`nondet_*`、`__CPROVER*`、`__builtin_prefetch`、`__builtin_expect`。其他无函数体的被调函数会使 `cbmc` 无法通过：`<immintrin.h>` 背后的 SIMD builtin，以及完整性关卡允许、但 CBMC 没有模型的 `memchr`、`strnlen`、`strstr`、`fputc`、`putc`。路径中对名为 `return_value_<f>` 的变量（`f` 为这类函数；CBMC 存放调用返回值的临时变量，程序中同名的变量也算）有赋值的违规是 `unmodelled-callee` 诊断，不是反例，不论失败的检查是否依赖该值。这条规则看的是路径而不是数据流：以 CBMC 5.95.1 实测的写法中，只有丢弃返回值的调用（`f();`）和把调用赋给与函数返回类型相同的普通变量（`x = f();`）不写入该临时变量，单靠这样的调用不会使违规变成诊断；声明时初始化（`int a = f();`）、带类型转换的赋值、赋给成员、数组元素或经指针赋值、用于表达式、作为实参以及 `return f();` 都会写入。CBMC 自己针对这类函数报告的 `<caller>.no-body.<callee>` 属性违规也是同一诊断。其他违规仍是反例。没有反例时关卡为 `INCONCLUSIVE`（状态 `UNKNOWN`）：把调用改写成普通 C 才能得到判定。写成 `extern inline` 的函数体在 CBMC 中对其他文件不存在；消息会指出它的位置：请去掉那里的 `inline`

### 未声明的函数（CBMC）

CBMC 把对未声明函数的调用视为返回 `int`，因此未声明的 `nondet_*` 输入只会取到转换成调用方类型的 `int` 值。`function 'f' is not declared` 警告是 `undeclared-function` 诊断，会使 `cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`）；违规仍是反例（上一行“[无函数体的函数](#无函数体的函数cbmc)”列为诊断的除外：未声明的函数若没有函数体，同样适用[上一行](#无函数体的函数cbmc)）。`leanc.h` 声明了 `nondet_int`、`nondet_uint`、`nondet_long`、`nondet_ulong`、`nondet_llong`、`nondet_size_t`、`nondet_char`、`nondet_uchar`、`nondet_short`、`nondet_bool`、`nondet_int32_t`、`nondet_uint32_t`、`nondet_int64_t`、`nondet_uint64_t`：其他 `nondet_*` 请在 harness 中以明确的返回类型声明（例如 `unsigned long long nondet_ulonglong(void);`）

### 隐式 int 声明、移位位数（CBMC）

CBMC 5.95.1 会默默接受没有类型说明符的声明（`extern nondet_wide();`、`static nondet_b();`、局部的 `const e = ...`、没有类型的 K&R 形参），并把它当作 `int`，因此这样的输入只涵盖 `int` 的值。`cbmc` 关卡对每个预处理后的单元（包括可编辑代码）运行 `gcc -fsyntax-only -Wimplicit-int -Wmissing-parameter-type`（使用 CBMC 预处理时的 gcc 标准）。每条带 `[-Wimplicit-int]` 或 `[-Wmissing-parameter-type]` 标记的诊断都是 `implicit-int` 诊断（列在 `details.implicit_int`），会使 `cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`）；违规仍是反例（“[无函数体的函数](#无函数体的函数cbmc)”一行列为诊断的除外）。

诊断 pragma 和系统头文件标记不能隐藏它。gcc 遇到语法错误会跳过其后的内容，因此被验证程序中任何带源码位置的 gcc `error:` 同样使 `cbmc` 无法通过：它是 `implicit-int-unchecked` 诊断，列在 `details.implicit_int_check.gcc_errors`。因此以下情况按设计为 `UNKNOWN`：harness 使用 gcc 不接受的 CBMC 专用语法（`__CPROVER_bool`、量词、函数契约或循环契约）、没有类型的 `_Alignas(T)`，以及 `-std=gnu89`/`-std=gnu90` 规格的代码或 harness 使用 gcc 的 gnu89 模式不接受的 C99 构造（如模板 harness 用到的 `for (size_t i = 0; ...)`，或 `restrict`）或隐式 int。

gcc 缺失、崩溃，或失败时没有带源码位置的错误，为 `TOOL_ERROR`；gcc 超时为 `TIMEOUT`。`inductive` 关卡对 inductive harness 的两份预处理文本（有无 `-DLEANC_VACUITY_CHECK`）运行同样的 gcc 检查，而且是在 Lean C 向其中插入任何内容之前；在那里，带标记的诊断或带源码位置的 gcc `error:` 都是 `ERROR`（`TOOL_ERROR`），所以 inductive harness 同样不能使用 gcc 不接受的 CBMC 专用语法。两个关卡中，只要 CBMC 构建把 `char` 当作无符号，gcc 就会收到 `-funsigned-char`，因此关于 `char` 的 `_Static_assert` 在两个工具中读法相同。同一次运行也找出位数为负或不小于类型宽度的常量移位（`enum { SPAN = 1 << 32 }`）：在枚举常量、case 标签或数组大小中，CBMC 不报告任何问题并算出 0，而 clang 得到 `INT_MIN`。

每条带 `[-Wshift-count-overflow]` 或 `[-Wshift-count-negative]` 标记的 gcc 诊断都是 `shift-count` 诊断（列在 `details.implicit_int_check.shift_counts`），会使 `cbmc` 无法通过，即使该代码从不执行；定义在操作数之内的 enum 中的移位（`sizeof(enum { A = 1 << 3 })`）也一样，因为 gcc 不检查它。请对更宽的常量移位（`1ull << 32`）或减小位数。只报告 gcc 带标记的行：只写形参名称而没有类型的原型（`long f(x);`）只得到不带标记的 gcc 警告，不会被报告。合法的显式 `int nondet_x(void);` 仍只涵盖 `int` 的值：harness 即规格

### 会赋值的 harness 条件

`assert(rc = E)` 与 `LEANC_ASSUME(n = 8)` 会改写对象而不是比较它：`E` 非零时断言永远不会失败，而假设把 `n` 固定为 8。harness 或任何不可编辑的头文件中出现这种条件时，`cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`，原因代码 `harness_condition_assigns`；反例照常报告），在 inductive harness 中则是 `ERROR`。来源：[上一行](#隐式-int-声明移位位数cbmc)那次 gcc 运行的 `-Wparentheses`（任何直接当作真值使用的赋值：`assert`、不加括号就传递参数的宏、`if`、`while`、`for`）、CBMC 自己的警告，以及预处理文本中最外层运算符是 `=` 或复合赋值的 `LEANC_ASSUME`、`__VERIFIER_assume`、`__CPROVER_assert`、`__CPROVER_precondition`、`__CPROVER_postcondition` 与 `__CPROVER_cover`。

赋值转换为 `_Bool` 时 gcc 给出同一个警告，因此以下语句虽然不是条件也会被拒绝：`n` 为整数时的 `flag = n = 0` 与 `_Bool ok = n = 1`、返回 `_Bool` 的函数中的 `return g = v;`、参数为 `_Bool` 时的 `need(n = 0)`。有意的赋值只要自成一条语句，或显式比较其值，就能通过：`LEANC_ASSUME((x = nondet_int()) > 0)`、`assert((p = next(it)) != NULL)`、`flag = (n = 0) != 0`。不检测：自带括号的 `assert((rc = E))`、给参数加括号或取反的检查宏（`assert((c) && "msg")`、`if (!(c))`）、赋值外面的类型转换或逗号运算符、`assert(rc |= 1)`、位于条件更内层的赋值（`n == 8 && (n = 8)`）、`++` 与 `--`、参数不是 `_Bool` 的 helper 函数（`void check(int ok)` 与 `check(rc = E)`）、会写入的 helper 函数、`__builtin_choose_expr` 之内对枚举对象或位域的赋值、`assert`、`if`、`while` 或 `for` 中对 `_Atomic` 对象的赋值、名称带括号的内建函数（`(__VERIFIER_assume)(n = 4)`；此时报告会写明假设未列出）

## Lean C 补上的检查

### CBMC 漏掉的检查

CBMC 5.95.1 会漏掉其检查类别所承诺的一部分错误；Lean C 对每个运算符与算术类型与 clang 的 sanitizer 逐一比对，并把缺少的检查加入 CBMC 读取的文本。在每个规格中：

- 离开成员数组或二维数组一行、但仍在对象内的下标（`table.cell[-1]`、`grid[r][-1]`、`p->cell[4]`；经由指针时，struct 的最后一个数组只有在长度为 `[]`、`[0]` 或 `[1]` 时才可以比声明的长），
- 向量之外的下标，
- 由 0 往下回绕的 `size_t` 下标（CBMC 把它当作负数而接受：`n` 为 0 时的 `own[n - 1]`），
- 落在数组外的地址 `&t[i]`，
- 库函数读写超出其实参所来自的成员数组或一行的末端（`strcpy(p->nick, name)`、`memcpy(p->key, s, n)`、`strlen(p->code)`，表格已满时的 `strcpy(p->names[n], name)`；
  - 经由 `?:`、局部指针 `char *at = p->nick;`、形参（`set(p->nick, name)`）或函数返回值（`strcpy(place(p), name)`）也一样，程序存在 struct、数组或静态变量中，或经由函数指针传递的指针（`strcat(cursor->at, name)`、`strcpy(team->first->name, name)`）也一样，而这种程序把 `strcat` 或 `strncat` 本身当作函数指针使用时会被拒绝（`ERROR`，`operand-types`），由 struct、一行（`&names[i]`）或单一成员的地址，或以 `offsetof` 做出的字符指针可能到达 `strcat` 或 `strncat` 时也一样：请直接写数组本身，`p->name` 或 `names[i]`；
  - struct 的最后一个数组长度为 `[]`、`[0]` 或 `[1]` 而该 struct 之后还有其他数据时，对它的 `strcat` 与 `strncat`，以及同一次调用中编号相差 16 的两个数组参数，也会被拒绝；
  - 而若某个数组由另一个存起来的指针所标记的数组末端开始，或与一个较短的已存数组（union 的两个成员）由同一处开始，经由存起来的指针对它做的正确 `strcat` 也会被报告，对函数由其参数（第一个成员）转成的 struct 所做的（`owner_of(p->name)->city`）也一样：请在该调用中直接写出数组名称；
  - CBMC 对这种程序约需多六成的时间；
  - memcpy 与 memset 也以成员为准，因此要以一次调用清除多个成员时，请写 `(char *)p + offsetof(struct s, first)`；
  - 同一表格的整行可以一起移动；
  - 像 `container_of` 那样由成员算回的 struct 指针代表整个 struct），
- 这样的指针在其数组之外读写的元素（`at[i]`、`*at++ = c`、`item->price`，也包括 `&item->price`；指向一行的指针可以走过整个表格；存在内存中或经过 struct 指针的指针在此不跟踪：要发现那样的越界，请在 harness 中断言下一个成员），
- 浮点数除以 `-0.0`，
- CBMC 丢弃其值的表达式（只有 `default` 的 `switch`、`return (void)t[i];`、传给 `__builtin_prefetch` 的地址：预取超出数组末端也会被报告，因为该地址在 C 中未定义），
- 以及字节既非 0 也非 1 的 `_Bool`（union 的成员，或在转换 `_Bool *` 的源文件中的 `_Bool`；`*(_Bool *)&byte`；在声明为 `inline` 而不带 `static` 的函数中，只要任一源文件或 harness 转换它就检查；如果其他类型的字节可能进入 `_Bool`，就检查程序中的每个 `_Bool`，包括结构体成员：`memcpy(&message, wire, sizeof message)`、`(const struct frame *)bytes`、经由 `void *` 写入字节的函数。harness 若让这样的标志保持任意值，请用 `nondet_bool()` 赋值；只把结构体当作字节读取，或经由 `void *` 只传递同一种结构体的代码不需要）。

程序会执行到的头文件或 harness 中的汇编语句使关卡为 `UNKNOWN`（`cbmc-limit`），因为 CBMC 略去它的作用；文本为空的屏障、`pause`、`nop` 与内存栅栏可以接受，没有人调用的函数也可以。规格要求该类别时：`unsigned-overflow`：无符号数的 `-x`（CBMC 自己的检查对 0 以外的每个 `x` 都通过；`-1u` 也是回绕，请写 `UINT_MAX` 或 `~0u`）；`conversion`：放不进位域的值、由位域读入较小类型的值、转换为枚举类型的值、窄无符号对象的 `++` 与 `--`；`nan`：0 乘以无穷大；`float-overflow`：变成无穷大 `float` 的 `double`；`enum-range`：经由指针读取的枚举成员。

出错时是反例。在这样的规格中因无法加入检查而拒绝（`ERROR`，`operand-types`）：位域的 `++`、`--` 或 `+=`（`conversion`；请写 `s.n = s.n + 1`）、`x *= y`（`nan`）、`float` 与 `double` 的 `f += d`（`float-overflow`）、`offsetof(struct s, m[i - 1])`（`unsigned-overflow`）。完整的表见规格格式（CBMC 检查类别）

## CBMC 与编译器读到相同的文本

### 进入的文件（CBMC）

对每个可编辑源文件，该关卡还会以编译关卡的选项（与 integrity 相同）加上 `-dI -H -fshow-skipped-includes` 运行 `clang -E`，于是 clang 会在文本中标出每条 include 指令，并列出每条指令解析到的文件，包括因已包含而跳过的文件。该关卡按顺序把这些 include 与 `cbmc --preprocess` 文本进入的文件（linemarker 标志 1；只有 `<built-in>`、`<command line>` 与 `<command-line>` 不算文件）比较。每个路径都从快照（工具的工作目录）解析；经由 `/proc` 或 `/dev` 的路径（例如 `/proc/self/cwd/...`）无法按工具看到的方式解析，为 `ERROR`。

快照中的文件按项目路径计入，其他文件按完整路径计入，位于快照、运行目录与项目根目录之外的系统头文件会被略去（clang 与 gcc 各带一份）。clang 进入的每个文件都必须是 CBMC 的 gcc 接下来进入的文件。在 clang 因同一文件已包含而跳过的地方，gcc 可能会再次进入该头文件（gcc 按目录查找 include guard）；只有当这次进入没有输出文本，且该单元的项目文件中没有 `??/` 或 `??=` 三字符序列或原始字符串字面量（两个预处理器的读法不同）时，才略去这次进入。其他情况都在任何 CBMC 运行之前即为 `ERROR`（`TOOL_ERROR`）：改变 clang 所进入项目文件的、CBMC 未收到的包含搜索选项（`-iquote`、`-isystem`、`-idirafter`、`-F`、`-iprefix` / `-iwithprefix`、`-fms-compatibility` 等）、module map 或 gcc 跳过的头文件，否则会让 CBMC 检查与 clang 编译的不同的文本。只有在该单元的项目文件都不自行写入行标记时，工具的输出才显示它们读了哪些文件，因此这类文件中的 `#line`、GNU linemarker 或 `??=` 三字符序列为 `ERROR`。

在含 `cbmc` 或 `wp` 的规格中，作为包含搜索路径的文件（header map：clang 会读取，gcc 会忽略）是 integrity `ERROR`。以 `<` 开头或含控制字符的规格路径会被拒绝，`compile.flags` 也不得含 `-working-directory`，因为该比较从工具的输出读取文件名。`inductive` 关卡需要 `cbmc`，并会再次预处理每个可编辑源文件；其文本必须与 `cbmc` 关卡检查过的文本（`build/cbmc/verify/`）逐字节相同，否则为 `ERROR`，因为两个关卡之间预处理器能看到的文件可能已改变；由“[枚举、位域、union（CBMC）](gate-cbmc-c-code.zh-Hans.md#枚举位域unioncbmc)”一行转换的单元随后编译 `cbmc` 关卡转换后的副本

### 程序文本（CBMC）

该关卡随后比较文本本身：对每个可编辑源文件和 harness，比较 clang 的文本与 `cbmc --preprocess` 文本中属于项目文件的行。harness 由 `clang -E` 读取一次，使用编译选项、该标准的 gnu 变体、`-D__CPROVER__` 与 Lean C 的包含目录，它进入的文件也按[上一行](#进入的文件cbmc)比较。记号相同即为一致；以下写法视为相同：值与类型相同但写法不同的数字（`2147483647` 与 `0x7fffffff`，两个编译器的 `DBL_MAX`）、glibc 的 `assert` 展开成的两种形式（不比较它的文本参数），以及 `#pragma clang diagnostic` / `#pragma GCC diagnostic` 行。其他差异只有在 clang 把两份文本编译成相同的代码时才接受：`-O1`、不跑优化 pass 的 LLVM IR，带 address、未定义行为与整数 sanitizer 的检测代码。做这项比较时，每个 `assert` 都写成同一种形式，并从两份文本中去掉只供优化器参考、CBMC 会忽略的属性（`always_inline`、`noinline`、`cold`、`hot`、`leaf`、`malloc`、`alloc_size`、`returns_nonnull`）。

项目文件写出非 `static` 的 `inline` 函数（clang 可能不输出其函数体），或文本写出 `no_sanitize` 时，代码无法比较，差异仍是差异。若项目文件定义或取消定义了一个宏（即使在两个工具都不进入的分支里），而项目之外的头文件在其后读取它（`<stdint.h>` 之前的 `__uint16_t`），也要求相同的代码；`_GNU_SOURCE` 等特性测试宏与 `NDEBUG` 除外。项目文件提到的函数对其中一个工具是另一个库函数时，也要求相同的代码：有 `_GNU_SOURCE` 时 `strtol` 就是能读 `0b1` 的 `__isoc23_strtol`，所以只对 clang 定义该宏的头文件会被拒绝。否则该关卡不能通过：结果是 `INCONCLUSIVE`（`UNKNOWN`，原因代码 `project_text_differs`，列在 `details.project_text`），原因会说明为何没有接受（代码不同、编译失败或超时），而反例仍是反例。

常见原因是受保护头文件或 harness 检测 `__clang__`、`__GNUC__`、`__STDC_VERSION__`、`__OPTIMIZE__`、`__CPROVER__` 或 `__has_include`，或含有三字符序列；规格定义了 `NDEBUG`（CBMC 从不收到它）而可编辑代码使用 `assert` 是另一种原因。`inductive` 关卡以同样方式比较它的 harness，有差异时为 `ERROR`（编译超时则为 `TIMEOUT`）

### 共享定义（CBMC，C）

受保护头文件可以定义具有外部链接的函数或对象，而 harness 与可编辑代码都会编译它。CBMC 对所有单元只保留一个函数体，原生测试驱动程序也可能绑定到可编辑代码的那一份。`cbmc` 关卡在每个单元的符号表中比较这类定义的类型与值，并追踪它使用的文件内局部名称与类型；对两个可编辑文件都定义的函数也是如此。出现差异，或其中一个文件的其他代码也使用它所用的非 `const` 文件内局部对象（或指向非 `const` 复合字面量的文件内局部对象）时，关卡不会得到 `PASS`（`ERROR`，规则 `shared-definition-differs`，`details["shared_definition_problem"]`）；反例仍会报告。若可编辑文件输出受保护头文件的 `inline` 函数，而其函数体用到该文件声明的文件内局部名称、非 `const` 的文件内局部对象（不论其他代码是否使用；`static const char *names[]` 是，`static const char *const names[]` 不是），或无法判断来源或 `const` 的文件内局部名称（以 `##` 组成的名称、只通过 typedef 得到的 `const`），完整性关卡报告 `SYMBOL_OVERRIDE`。头文件声明的数组没有大小，而可编辑文件在包含该头文件之前就定义了它的大小，也算作差异；请在 `#include` 之后定义。在头文件中使用 `static inline` 可避免这两种情形

### CBMC 预处理选项（CBMC）

`cbmc --preprocess` 会把它的选项（`-I`、`-D`、源文件路径）交给 shell 命令行，所以其中某些字符可以改变该命令，使 CBMC 检查的文本与 clang 编译的不同。`cbmc` 与 `inductive` 关卡每次运行 `cbmc --preprocess` 之前，每个参数都只能由字母与数字（任何文字系统，含其组合符号）、`_ @ % + = : , . / - ~` 和空格字符（不含 tab 与换行）组成，且不能以 `~` 或空格开头。这涵盖 `compile.defines`、`compile.flags` 中的 `-D` 与 `-I`、`sources.include_dirs`、源文件与 harness 的路径，以及 Lean C 自己的 include 目录。出现其他字符时不对该单元运行 CBMC，该关卡为 `ERROR`（`TOOL_ERROR`）；`cbmc` 关卡另给 `cbmc-shell-text` 诊断，`inductive` 关卡只在摘要中指出该参数（只有 inductive harness 的路径含有这种字符时，拒绝的是 `inductive` 关卡），`leanc spec review` 和 `spec approve` 则把 harness 显示为 `NOT READ`。

代价：`LIMIT=(4 * 2)`、`AREA=2*3`、`SQUARE(x)=((x) * (x))` 这类值，虽然 CBMC 目前读得正确，也会被拒绝；请写成 `LIMIT=8`，或在受保护头文件中 `#define` 该宏；路径则请重命名文件或目录，若是 Lean C 自己的路径则请移动 Lean C

### `#pragma CPROVER`（CBMC）

不论 `#pragma CPROVER check push` 及其后的 `#pragma CPROVER check disable "bounds"` 出现在单元的什么位置，CBMC 5.95.1 都会执行（前面没有 push 的 disable 会让它崩溃）：受保护头文件中、harness 中、一行里其他记号之后，甚至在它忽略的属性内的两个引号之间。此后的代码就不再做所指名的检查。`cbmc` 关卡在任何 CBMC 运行之前，在 `cbmc --preprocess` 为每个单元（每个可编辑源文件和 harness，包括 vacuity 文本）输出的文本中查找连续的 `#`、`pragma`、`CPROVER`（之间只允许 CBMC 接受的空白）。

命中即为 `cprover-pragma` 诊断，`cbmc` 为 `ERROR`（`TOOL_ERROR`）。查找不跳过字符串字面量，所以拼出该 pragma 的字面量也会被拒绝；harness 也不能为自己的代码使用该 pragma：harness 包含可编辑文件时，CBMC 可能保留 harness 那份函数副本。`leanc spec review` 和 `spec approve` 以同样方式读取 harness，所以带有该 pragma 的 harness 会显示为 `NOT READ`

### `__CPROVER_` 名称（CBMC）

verify 运行之后，预处理单元的 `cbmc --show-symbol-table`（若之后有 vacuity 运行则用 vacuity 单元，因为只在探针位置使用的名称在 verify 单元中未被使用而被丢弃）中不能有位于源文件里、名称以 `__CPROVER_` 开头的符号（函数、参数、局部变量、全局变量、typedef；看基本名称或最后一个 `::` 部分）。参数 `void (*__CPROVER_assert)(int, const char *)`、这种类型的局部变量或 `__CPROVER_assert` 的定义，会让 `LEANC_REACH`、`LEANC_ASSUME` 和 Lean C 插入的检查调用 harness 代码；这样的程序为 `ERROR`（`TOOL_ERROR`）。归纳关卡对它两个构建的链接后符号表套用同一规则。块作用域内重新声明内置函数也会被拒绝

## 在编译后的程序上再试一次

### 原生重放（CBMC）

最后一步，仅在该关卡将要通过时，把 CBMC 自己选出的输入，以及之后改动过的副本，放到编译后的程序中运行：[上一行](#未到达的代码cbmc) `--cover location` 运行的各条路径，以及到达 `LEANC_REACH` 探针的路径。读取 union 中与指针共用字节的数的程序会多一次短的 CBMC 运行（见[上面的地址一行](gate-cbmc-c-code.zh-Hans.md#溢出检查浮点转换旧式调用地址cbmc)），它的路径排在最前。打印路径的运行完成后，再运行一次，以 `--cover condition` 为断言以外每个条件的两种值各要一个输入；这些输入排在所有其他输入之后，也没有副本，因此不会占去其他输入的份额。此外不增加任何 CBMC 运行，除非打印这些路径的运行在代码块清单完成之前就停止（时限，或 64 MiB 的输出），或 CBMC 在构造路径时报告错误：此时不打印路径再运行一次，但时间用尽时求解器仍在工作的情况除外（`verification.coverage: true` 会以完整时限再运行）。

已批准的 harness 以 clang 与 AddressSanitizer 编译，并与以 `compile.flags`、AddressSanitizer 与 UndefinedBehaviorSanitizer 构建的可编辑源文件链接；CBMC 选定的每个值（没有参数的 `nondet_*` 函数、harness 中未初始化的变量、`malloc` 的内容、失败的分配）按路径的顺序提供。CBMC 所选的输入还会在以 `-fno-inline` 构建的第二个程序中再运行一次，因为内联会隐藏已结束变量的使用。`compile.flags` 含有优化级别时，每个运行到底的输入与副本还会以完全按项目方式编译的可编辑源文件再运行一次（见“[sanitizer 构建](gate-sanitizer.zh-Hans.md#sanitizer-构建)”一行）；只在那里失败的检查同样得到 `UNKNOWN`。

Lean C 保存的各次运行的输入有总量上限：每次运行读取的输入在约 2 KB 以内时，512 个副本都放得下；输入太大而没有保存的运行，其数量列在假设中。副本共 512 个。前 256 个替换一部分或全部的值：小的数、CBMC 所选值的相邻值、类型的上下限、2 的幂、harness、源文件与头文件中写出的常量、同一次运行中先前读到的值、随机位。随机数由 harness 文件的哈希值开始，因此两次相同的运行会尝试相同的副本；项目中写出的常量越多，每个常量被尝试的次数越少。其余 256 个跟着程序所做的比较走（整数的比较、`switch`、`memcmp`、`strcmp` 与 `strncmp`，以及 UndefinedBehaviorSanitizer 对索引、移位与除数的检查）：一个副本稍微改动一个输入，Lean C 看哪些比较随之改变，接下来的副本就得到使两侧相等或相差一的输入值，中间经过加法、乘法、除法、移位、异或，或必须先相符的校验和时也一样。

走到新的比较的副本成为其他副本的起点，除非它运行得很久。浮点输入与浮点比较不在其中。没有比较可以跟着走时，副本与前 256 个一样产生。被 harness 的假设拒绝的副本会丢弃并计数；其余每一个都在 CBMC 的结果涵盖之内。填写了 `malloc` 内存、而可编辑代码随后从中读到 0 与 1 以外的 `bool` 的副本同样丢弃并计数：这种内存的字节是在不知道其类型的情况下选出的。在这种输入上断言失败或 AddressSanitizer 报告错误，表示 CBMC 与编译后的程序不一致；UndefinedBehaviorSanitizer 报告错误，表示有 CBMC 没有报告的未定义行为。

以 SIGABRT 之类的信号结束、或以非 0 退出状态结束的运行，与失败的断言相同。以上情况下该关卡都是 `INCONCLUSIVE`（`UNKNOWN`），并写明输入值、文件与行号。CBMC 只用编译后的程序不会有的值才到达某个 `LEANC_REACH` 时也一样：CBMC 自己到达它的路径在编译后的程序中停在某个假设，而且没有其他运行到得了那里（harness 对地址作了假设，或 inductive harness 用到静态存储期的对象时不作此判断，因为后者在那里可以从任何值开始）。除此之外不改变判定。反例的输入也会运行：反例的文字写明编译后的程序用这些输入是否同样失败（这种运行显示不出的失败除外：内存泄漏、无符号溢出、转换），状态仍是 `COUNTEREXAMPLE_FOUND`。

可编辑代码中的未定义行为，包括它所用头文件的宏或 inline 函数里的，即使编译器照原意处理也算在内：由空指针算出的成员地址（手写 `container_of` 中的 `&((struct node *)0)->link`；请改用 `offsetof`）、内容为任意字节的 `bool`，包括 harness 没有设置的 `malloc` 内存中的（请假设该字节为 0 或 1，或以 `nondet_bool()` 设置该成员）、经由其他函数类型的指针调用函数（为 `qsort` 转型的、参数带有具体类型的比较函数）、未对齐的访问。harness 自己的代码中，只有 AddressSanitizer 的报告算在内。

harness 自己定义的系统函数（例如 `clock_gettime` 的替身）只供被测程序使用，重放本身从不使用；但如果 harness 定义了 AddressSanitizer 自己在 `main` 之前就调用的函数（`free`、`sysconf`、`getrlimit`、`atexit`），或由重放填写其结果的 `malloc`、`calloc`、`realloc`，则不进行重放。验证假设写明有多少输入与副本运行到 harness 结束、有多少副本是由比较选出的，以及其余输入为什么没有运行到底：路径比 harness 先结束、某个假设不成立、时间用尽（每次运行 2 秒 CPU 时间、所有运行合计 10 秒，乘以 `--timeout-scale`；对等待不动的运行则是四倍的实际时间；构建程序的时间不计）、运行所需的内存超过 `tests.memory_mb`（有三次运行超过这些限制之后，不再启动其他副本）、分配失败，或某个值无法照 CBMC 的选择提供（对象的地址、union、`long double`，或赋值运算两侧都有调用，例如 `a[nondet_uint() & 7] = nondet_int()`，CBMC 与 clang 选择的顺序不同）。这是关于这些输入的证据，不证明 CBMC 与编译后的程序一致：需要特殊值才出现的差异仍可能漏掉。

只在 Linux 上、规格含有 `sanitizer` 关卡且可编辑代码可以执行（沙箱或 `--allow-unsandboxed`）时进行；harness 使用 `__CPROVER_assume` 与 `__CPROVER_assert` 以外的 `__CPROVER_` 函数，或其 `main(int argc, char **argv)` 读取参数时不进行（`(void)argc;` 不算读取；此时以 `argc` = 1 运行）；不进行时假设中写明原因。`inductive` 关卡最后也对 inductive harness 做同样的步骤：它的大小没有实际上限，所以常常只有小的副本会运行；在那里失败的输入也会结束只能修改循环契约的修复轮次

### CBMC 也必须有的运行（CBMC）

再之后，也是最后一步：在 CBMC 的公式中寻找原生重放中运行到底的最多 16 次运行，`nondet_*` 的值相同，而且直到 harness 结束，它的断言中的数值以及它的变量在每个 `LEANC_REACH` 处的数值也相同。CBMC 的结论涵盖每一次运行，所以它没有的运行表示它计算这个程序的方式与编译后的程序不同，不论原因为何：`INCONCLUSIVE`（`UNKNOWN`），并写明输入，以及 CBMC 没有算出的第一个数值、它的名称与行号。例如无穷大减无穷大在 x86-64 上得到带负号的 NaN，在 CBMC 中则不带。程序从未设置的内存在 CBMC 中不加限制，但有两样东西 CBMC 是固定的，编译后的程序则没有规定：初始化之后结构体的填充字节与未命名的位，以及地址。所以项目把结构体或指针的字节当作数值查看时（`memcpy`、类型转换、union），CBMC 没有的运行会先在另一次编译中重复 16 次，未设置的内存为其他值，栈、堆与静态对象位于其他地址。其中会改变的数值（例如这种字节、复制到字节缓冲区中的指针、指针的哈希值）不比较，并写在验证假设中；其余的再找一次。

由地址算出、16 次都相同的数值（例如它的最高位）仍要比较：不要把它放在 `LEANC_REACH` 看得到的变量中。在这些运行中失败的检查与原生重放中失败的检查一样回报。不比较的有：指针、`long double`、变量中的枚举、位域与 union 成员、类型以 `typeof` 写出的元素、数组第 8 个之后的元素、一个探针处第 32 个或一次运行中第 128 个之后的数值，以及 harness 看不到的数值。这会多一次 CBMC 运行，时间大多为探针那次的一到三倍；预计超过其他运行 CPU 时间四分之一，或探针那次达到上限时略过。验证假设写明比较了多少次运行，或为什么没有比较。这是证据而不是证明：只涵盖试过的输入
