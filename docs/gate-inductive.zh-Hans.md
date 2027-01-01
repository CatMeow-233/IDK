# `inductive` 关卡

[README](../README.zh-Hans.md) · [English](gate-inductive.md) · **简体中文** · [繁體中文](gate-inductive.zh-Hant.md)

opt-in 的 `inductive` 关卡用于循环太长、无法展开的函数。您为每个循环写一份契约，CBMC 以归纳法证明该契约对任意轮数都成立。本页说明如何启用该关卡、它的 harness 与契约应该怎样写，以及判定的含义。规格的字段见[规格格式](spec-format.md)（繁体中文）。

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](limitations.zh-Hans.md)中。它们都不会把失败变成成功。

每一节原本是同一张表格中的一行，所以文中把各节称为“行”；链接指出所指的是哪一节。

目录：

- [启用](#启用)
  - [Inductive profile（opt-in，C）](#inductive-profileopt-inc)
  - [`inductive` 关卡（opt-in）](#inductive-关卡opt-in)
- [harness 与契约](#harness-与契约)
  - [inductive harness](#inductive-harness)
  - [inductive 构建](#inductive-构建)
  - [带契约的循环改变了什么](#带契约的循环改变了什么)
- [判定](#判定)
  - [inductive 判定](#inductive-判定)

## 启用

### Inductive profile（opt-in，C）

**安装**：除 `cbmc` 外不需要别的：Ubuntu 24.04 的软件包就是 CBMC 5.95.1（唯一经过测试的版本），并附带 `goto-cc` 与 `goto-instrument`

**规格**：受保护的 `inductive.harness`、可编辑的 `inductive.contracts`、`inductive.functions`（含 `target.function`），关卡 `inductive` 与 `cbmc` 并列

**对状态的影响**：`cbmc` 也通过时为 `VERIFIED_INDUCTIVE`（exit 0）；永远不会产生 `PROVED`；证明无法下结论时为 `UNKNOWN`，此时修复只能改契约文件

### `inductive` 关卡（opt-in）

在 `cbmc` 之后运行，前提是规格的 `gates` 列出 `inductive`；此时规格验证器要求有 `inductive` 段落、`cbmc` 关卡以及 `verification.malloc_may_fail: false`。与 `cbmc`、`wp`、`lean` 一样，它只在完整性关卡通过、并且受保护文件再次与批准比对之后运行。它需要 `cbmc`、`goto-cc` 与 `goto-instrument`（`LEANC_CBMC`、`LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT`），三者的版本行都恰好有一个 `(cbmc-X.Y.Z)` 标记，且都是同一个经过测试的版本（只有 5.95.1），`goto-cc` 必须以 gcc 身份运行（`gcc (goto-cc ...`）；否则为 `ERROR`。该关卡的每次工具运行（预处理、goto-cc、goto-instrument、两次 CBMC 运行以及其间的性质列表）都受 `verification.timeout_s` × `--timeout-scale` 与 `verification.memory_mb` 限制；超时就是 `TIMEOUT`，永远不是部分通过。目标函数必须被 claim，这可能使关卡变慢（`examples/inductive_sponge`：verify 运行约 35 秒 CPU 时间，vacuity 运行约 11 秒）

## harness 与契约

### inductive harness

`inductive.harness` 受保护。它的 `main()`（只定义一次，且在该文件中）以 `LEANC_ASSUME` 在任意状态上假设状态不变量，直接调用 claimed 函数，在调用之后断言，并至少含有一个 `LEANC_REACH`。Lean C 对自己的副本插桩，以下每一项都是 `ERROR`：

- 某条路径在 harness 的一次 claimed 调用之后又到达第二次 claimed 调用（由插入的断言逐路径检查，因此没有 claimed 函数会从另一个函数的结束状态开始）；
- 在 claimed 调用之后出现 `LEANC_ASSUME` 或 `__VERIFIER_assume`（同一函数内静态检查，并逐路径检查），或在假设中调用 claimed 函数；
- 出现字符串 `__VERIFIER_assume` 或 `__CPROVER_assume`（以 asm label 或 alias 属性给函数取这个名称）；
- claimed 函数以直接调用以外的方式使用，或从未被调用；
- 在函数体中引用 `main`；
- 在进入 claimed 函数之前运行了可编辑源文件中的任何函数（假设中的可编辑 predicate、setup 调用、claimed 调用的参数：每个可编辑函数都会被插入入口检查）；
- `main()` 中除了唯一一个位于最后的顶层 `return` 以外的 `return`，或 `main()` 中的 `goto`；
- `main()` 中从最后一个 `LEANC_ASSUME`（没有就从开头）到第一次 claimed 调用结束之间的 `=`、复合赋值、`++` 或 `--`，一般声明 `T x = ...;` 的 `=` 除外；
- harness 翻译单元或其头文件中使用 `exit`、`abort`、`_Exit`、`quick_exit`、`longjmp`、`raise`、`err`、`errx`、`verr`、`verrx` 或其他会结束或跳出路径的名称，即使只是作为函数指针值；
- harness 翻译单元或其头文件中任何被 gcc 标记为没有类型说明符的声明，或 gcc 无法解析的文本（[隐式 int 那一行](gate-cbmc.zh-Hans.md#隐式-int-声明移位位数cbmc)的 gcc 检查）；
- 会赋值的条件（见[该行](gate-cbmc.zh-Hans.md#会赋值的-harness-条件)）；
- harness 翻译单元或其头文件中出现 CBMC 专用词表中的词（见 [inductive 构建一行](#inductive-构建)）；
- `leanc_` 名称；
- 读取 inductive 运行会保留其初始值的可编辑对象（const，或含 const 成分）；
- `#include` 可编辑源文件；
- 有无 `-DLEANC_VACUITY_CHECK` 的两次预处理结果除 `LEANC_REACH` 展开外还有差异。

不检测：harness 的其他代码也会缩小被覆盖的状态（声明的初始值、最后一个 `LEANC_ASSUME` 之前的写入、第一次 claimed 调用之后的写入、包住断言的分支、helper 函数；除 `__CPROVER_assume` 外，对 CBMC 内建函数的调用不会被列为假设，而 `__CPROVER_allocated_memory(0, 4096)` 会让 CBMC 接受空指针解引用，这是在单个文件上测得的），因此批准者必须审查整个 harness

### inductive 构建

该关卡只处理每个可编辑单元、harness（有无 `-DLEANC_VACUITY_CHECK` 各一次）及其复制模型的 `cbmc --preprocess` 输出（`SOURCE_DATE_EPOCH` 与有界关卡相同）；stderr 上的 `PREPROCESSING ERROR` 行、不是有效 UTF-8 的输出以及没有该单元本身 linemarker 的输出都是 `ERROR`。`inductive.contracts` 中的子句必须通过严格的文法（不允许调用、赋值、`++` / `--`、`?:`、逗号、取地址、`sizeof`、量词，也不允许 `sources.editable` 中定义的宏名或 `NULL`、`INT_MAX` 等标准宏名；见 [docs/spec-format.md](spec-format.md)），只有其完全加括号的渲染结果会被插入，位置是契约所在行上写出的那一个带 `{` 循环体的 `for` / `while` 循环；该循环体中的每个 `goto` 也写成 `{ ; goto out; }`，在 C 中意义相同，并避免 goto-instrument 5.95.1 让正确的循环失败（`loop_step_unwinding`）。其他位置，或无法编译的子句（例如受保护头文件中的宏名，在那里不会被展开），都是 `contract_rejected`（`INCONCLUSIVE`）。

`goto-cc --verbosity 2` 先编译可信单元（复制模型，然后是 harness），再编译可编辑单元。链接各单元之前，Lean C 读取每个单元单独编译后的符号表：可信单元（复制模型、harness 及其包含的头文件）与可编辑单元都定义的函数或对象为 `ERROR`，其中一个定义是 `static` 时、两者来自同一头文件行时也一样，因为 goto-cc 对每个名称只保留一个定义且不输出任何消息（请给可编辑的那个改名，或不要把该定义放在双方都会编译的内容中；受保护头文件中定义、且 harness 与可编辑源文件都包含的 C99 `inline` 函数会因此被拒绝，即使可编辑源文件带有它的 `extern inline` 声明）。

每个单元的符号表会先被检查：定义位置不指向任何文件的函数或对象（只有 `#line 1 "<reference>"` 这样的行指令才会把定义放在那里）为 `ERROR`，除非它是 CBMC 5.95.1 自己定义的 28 个对象之一；位于这种位置、名称带 `__CPROVER_` 前缀的形参或局部变量也是 `ERROR`，因为把名称绑定到单元的检查和拒绝声明 `__CPROVER_` 名称的检查都是按文件读取符号的。基于同样的原因，在编译任何内容之前还会检查每个可编辑单元和 harness 的预处理文本：位于名称为空、或以 `<` 或反斜杠开头的行标记之下的文本，以及任何不是位于预处理器所写的行标记、`#pragma` 或 `#ident` 行开头的 `#`，都是 `ERROR`（CBMC 5.95.1 还接受前面有空白、位于行中间、或带 `line` 字样的行标记；在这种位置重新声明内建函数，例如在 `#line 1 "<built-in-additions>"` 之后写 `void __CPROVER_havoc_slice(void *, unsigned char);`，会改变 CBMC 转换其调用实参的方式，而任何符号检查都看不到它）。该文本中的 `#pragma CPROVER` 行同样是 `ERROR`，不论它来自哪里（预处理器会把 `_Pragma` 运算符写成这样的行）：受保护头文件中的 `#pragma CPROVER check push` 加 `#pragma CPROVER check disable "bounds"` 会让 CBMC 对包含它的每个单元的其余部分关闭边界检查，而完整性关卡的 pragma 规则只读可编辑代码。

在编译任何内容之前，每个可编辑单元和 harness 的预处理文本（包括头文件，不含字面量）不得含有 CBMC 5.95.1 读作关键字或不带任何消息地丢弃、而 gcc 与 clang 读作普通名称的词：`__CPROVER_` 关键字（`__CPROVER_thread_local`、`__CPROVER_bool` 等）、`__declspec`、`_declspec`、`__offsetof__`、裸的 `offsetof`、`__cdecl`、`__cdecl__`、`_cdecl`、`__stdcall`、`_stdcall`、`__fastcall`、`_fastcall`、`__thiscall`、`__vectorcall`、`__clrcall`、`__w64`、不是作为属性名称的 `__aligned` / `__aligned__`、gnu89/gnu90 规格中的 `restrict`、构建标准不是 gnu 标准的规格的可编辑单元中的 `asm` 与 `typeof`（编译器在那里读作名称，CBMC 总是读作关键字），以及任何其他没有被调用的 `__CPROVER_` 名称；出现这样的词为 `ERROR`（名为 `__CPROVER_thread_local` 的 `typedef` 会让所声明的输入在 CBMC 中变成 `int`，名为 `__w64` 的字段会从结构体中消失）。

CBMC 5.95.1 以不同于 gcc 与 clang 的大小、对齐或精度处理的类型词在同样的文本中也是 `ERROR`：`__bf16`（CBMC 当作 IEEE 半精度）、`_Float32x`（4 字节而不是 8）、`_Float64x`（8 而不是 16）、`__float80`、`_Float128x`、`_Decimal32`、`_Decimal64`、`_Decimal128`，以及 `_Complex`、`__complex__`、`__complex`（CBMC 中对齐为 1，所以含有它的结构体布局不同）。按设计这也会拒绝诚实的项目：glibc 在 `_GNU_SOURCE` 下于 `<stdlib.h>`、`<math.h>` 和 `<wchar.h>` 中声明 `_Float32x` 与 `_Float64x` 函数，`<immintrin.h>` 使用 `__bf16`，`<complex.h>` 与 `<tgmath.h>` 使用 `_Complex`；这样的项目得不到 inductive 判定。

harness 中的 `long double` 也是 `ERROR`，依据是“[两个前端读法不同的词](gate-integrity.zh-Hans.md#两个前端读法不同的词)”一行。在链接后的符号表中，每个可信符号都必须仍绑定到它自己的定义，不得存在 `<可信名称>$link<N>` 重命名（两个 static 之间也一样：请给可编辑的那个改名），可编辑文件中的符号不得命名为 `leanc_...`，源文件中也不得声明 `__CPROVER_` 名称；否则为 `ERROR`。goto-cc 的 `function 'f' is not declared` 警告是 `undeclared_function`（`INCONCLUSIVE`）。之后运行 `goto-instrument --dfcc main --apply-loop-contracts`（从不使用 `--loop-contracts-file`，也从不省略 `--dfcc`）；harness 与 CBMC 函数库之外仍没有契约的循环是 `loop_without_contract`（`INCONCLUSIVE`），且不运行 CBMC。`memcpy`、`memmove` 与 `memset` 被替换为模型：检查来源与目的范围（`memcpy` 还检查不重叠），然后让目的内容变成任意值；非 const 的 static 对象从任意值开始；内存分配永不失败

### 带契约的循环改变了什么

CBMC 5.95.1 证明循环契约时，从一个状态出发，其中它看到会改变的每个对象都是任意值。它会漏掉一些，所以下列情形由 Lean C 自己处理。大小不是常量的范围 `__CPROVER_object_upto(p, n)`，其最后一个元素曾保留旧值：Lean C 提供让该范围变为任意值的函数，并且该函数检查自己的结果（检查失败时为 `contract_rejected`：此时请直接写该数组，例如 `m[row]`）。在下列情形，该关卡在任何证明之前就是 `INCONCLUSIVE`：带契约的循环直接或间接调用的函数含有非 const 的静态局部变量（请在文件作用域声明它，并列入 `assigns`），或名为 `nondet...`、`__VERIFIER...`、`_assert`、`_wassert`；它调用 harness 中含有循环的函数（`loop_without_contract`：CBMC 不会拿该循环的写入与 `assigns` 比较；请不用循环来写该函数；`do { ... } while (0)`，包括宏里的，只有含 `break` 或 `continue` 时才算循环，可编辑代码中也一样）；变量名称以 `$object` 结尾；代码通过可能是任意地址的指针写入，例如 `assigns` 某一项涵盖的指针（此时 CBMC 可能不改变任何对象），或通过它多次读取而各次读取的值可能不同（此时 CBMC 可能让它们得到同一个值）；请不要把指针列入 `assigns`，改为移动下标，或让每次迭代在指针或内存改变之前完成所有读取。

CBMC 还会丢掉紧接在循环之前的跳转（`if (c) { while (...) } else ...` 曾丢掉 `else` 分支），所以 Lean C 把每个循环放进独立区块，前面有一个恒成立的假设，并事后检查链接后的程序。在第一轮就结束的内层循环，曾没有与外层的 `assigns` 比较：现在外层子句必须涵盖内层的每一项，外层循环所调用函数中的循环也一样。`assigns` 中的位域是 `contract_rejected`（请写整个 struct：`*c`）；循环写入可能跨到下一个字节的位域（从第 4 位开始的 8 位）时，`assigns` 必须涵盖整个 struct。

可编辑代码与子句不能使用 `lean_c_` 开头的名称。实参比函数声明的参数多的调用（`...`），若该函数写入或调用任何东西，则为 `INCONCLUSIVE`：DFCC 会丢掉它的可写清单。带契约的循环不能分配或释放内存；消息会说明，也会对 `_Bool`、离开内层循环途中改变的变量、从循环中调用自己的函数指出解决办法

## 判定

### inductive 判定

verify 运行是 `cbmc dfcc.goto --no-library <checks> --retain-trivial-checks --unwind U --unwinding-assertions --no-self-loops-to-assumptions [--object-bits N] --json-ui`，其中 U = max(`verification.unwind`, 最长的 assigns 列表 + 2)，且只有强制检查类别（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、`undefined-shift`）：从任意状态出发，合法的模运算与泄漏没有意义，因此 `verification.checks` 与 `contract.safety` 的类别只保留有界结果。每个契约都必须对应恰好一个 CBMC 循环，且该循环具备全部五个类别 `loop_invariant_base`、`loop_invariant_step`、`loop_decreases`、`loop_assigns`、`loop_step_unwinding`（否则为 `ERROR`）；完全没有这些性质的契约（其循环无法从 harness 到达）是 `contract_rejected`。

vacuity 运行不带检查选项，也不带 `--no-self-loops-to-assumptions`，而且只判定探针：`--show-properties` 列出同一程序的性质，其中每个探针以 `--property` 选中（列表无法解析，或选中的探针没有结果，为 `ERROR`）。它必须到达每个 `LEANC_REACH` 位置、每个 claimed 函数入口的 `leanc_function:<f>` 探针、每个带契约循环体开头的 `leanc_loop:<file>:<line>` 探针（内层循环取外层循环的后续轮次，所以 `for (j = 0; j < i; j++)` 没有问题），以及每次 claimed 调用之后的 `leanc_return:<f>` 探针；不可达的探针是 `vacuous_harness`。

不成立的性质给出 `INCONCLUSIVE` 与原因代码：`inductive_step_failed`、`suspected_non_termination`（decreases 子句，位于该循环）、`unwind_insufficient`、`unmodelled_callee` 或 `property_unproved`。这些失败的 kind 是 `unproved`，永远不是反例，因为每次 claimed 调用与每个循环都从任意状态开始，而真实执行可能永远到不了那个状态。无法判定的性质、违反 harness 规则，或 CBMC 的性质列表中缺少 harness 断言，都是 `ERROR`。该关卡的结果是 `PASS`、`INCONCLUSIVE`、`TIMEOUT` 或 `ERROR`，永远不是 `FAIL`。在这些运行旁边，CBMC 还会不带契约检查同一个链接后的程序，每个循环在 `verification.unwind` 处截断，最多约 10 秒：在那里失败的检查是一次真实的执行，因此取消成功；没有答案则不改变任何事。必需的 `PASS` 加上 `cbmc` `PASS` 得到 `VERIFIED_INDUCTIVE`，它陈述的范围列在 `assumptions` 中
