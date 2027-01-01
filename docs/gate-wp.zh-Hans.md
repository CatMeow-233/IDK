# `wp` 关卡（Frama-C/WP）

[README](../README.zh-Hans.md) · [English](gate-wp.md) · **简体中文** · [繁體中文](gate-wp.zh-Hant.md)

`wp` 关卡用 Frama-C/WP 证明：对契约允许的每一个输入，代码都满足以 ACSL 写成的契约。它是得到 `PROVED` 状态的唯一途径。本页说明需要安装什么、WP 对哪些 C 代码的建模不精确、关卡如何处理，以及完成的证明在算数之前如何再试一次。

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](limitations.zh-Hans.md)中。它们都不会把失败变成成功。

每一节原本是同一张表格中的一行，所以文中把各节称为“行”；链接指出所指的是哪一节。

目录：

- [安装](#安装)
  - [Frama-C/WP + ACSL](#frama-cwp--acsl)
- [证明算数之前检查什么](#证明算数之前检查什么)
  - [进入的文件（WP）](#进入的文件wp)
  - [模型缺口（WP）](#模型缺口wp)
  - [Frama-C 读法不同的代码（WP）](#frama-c-读法不同的代码wp)
  - [对 WP 的更正](#对-wp-的更正)
  - [程序文本与大小常量（WP）](#程序文本与大小常量wp)
- [完成的证明再试一次](#完成的证明再试一次)
  - [smoke test（WP）](#smoke-testwp)
  - [原生运行（WP）](#原生运行wp)

## 安装

### Frama-C/WP + ACSL

**安装**：`sudo apt-get install -y opam z3 cvc5 && opam init -y && opam install -y frama-c alt-ergo`（Ubuntu 的 `frama-c-base` 不含 WP）

**规格**：ACSL 契约写在受保护头文件中，关卡 `wp`

**对状态的影响**：`PROVED` 唯一的途径；证明修复让 AI 补上 loop invariant

## 证明算数之前检查什么

### 进入的文件（WP）

Frama-C 以 `gcc -E -C` 预处理，其后依次是作为 `-I` 的 `sources.include_dirs` 与 Frama-C 自己的参数（机器模型、自带的 libc、`compile.defines`），因此快照根目录（`-I.`）与 Frama-C 的 libc 都不会先于项目的包含目录被搜索。Frama-C 会保留其预处理文本，该关卡对每个可编辑源文件将其与 clang 的 include 记录比较，方式与 CBMC 相同，只是只比较快照中的文件：Frama-C 以自带的 libc 代替系统头文件，因此快照之外的文件无法与 clang 的对应。该单元的项目文件含 `#elifdef` 或 `#elifndef`（Frama-C 的 gcc `-std=c11` 会忽略它们）时为 `ERROR`。

缺少文本或有任何差异时，在读取证明结果之前即为 `ERROR`（`TOOL_ERROR`），例如 gcc 跳过的头文件、与 Frama-C 的 libc 内部包含的头文件同名的项目头文件（`include/strings.h`，Frama-C 的 `string.h` 会包含它），或经由 `/proc` 或 `/dev` 的路径。比较前先将两个文本中的注释替换为空白（gcc `-C` 会保留注释，注释中的一行可能看起来像 linemarker），且不合并以反斜杠结尾的行。名称以 `__fc_` 开头的快照文件（Frama-C 自身头文件的前缀，例如 `__fc_machdep.h`）为 `ERROR`，因为项目的包含目录现在排在最前面。

项目路径含字母、数字与 `_ . / + - @ ,` 以外的字符（空格、引号或其他 shell 字符）时，在 Frama-C 运行之前即为 `ERROR`：Frama-C 会把其临时目录不加引号地传给预处理命令。随后 Frama-C 为注解处理重新词法分析其预处理文本，并解析结果（保留下来的 `.pp` 文件）。ACSL 注解与 gcc `-dD` 宏行以外的每一行都必须相同，否则该关卡为 `ERROR`：Frama-C 的这一步会把最后一个记号是反斜杠的 `#define`，或位于行中间的 `#define`，当成宏，并丢弃被并入其中的代码。注解的边界按 Frama-C 的 C 解析器读取 `.pp` 的方式判定（`//@` 注解在其行尾结束，`/*@` 注解在第一个 `*/` 处结束），而不是按注解处理那一步的方式；未在本行结束的字符串或字符字面量为 `ERROR`：那一步会把 `//@` 注解中未闭合的引号延续到之后的代码行。

### 模型缺口（WP）

WP 的 C 模型并不精确，所以错误的函数也可能让每个目标都得到证明。遇到下列情形时，该关卡以 `UNKNOWN` 结束，指出文件与行号（少数 Frama-C 警告没有行号）并说明该改什么：

- (1) Frama-C 打印了不在 Lean C 无害名单上的警告，例如访问 union 成员（`[wp:union]`：WP 没有为各成员共用内存建模）、它忽略的属性、不是字面量的 `printf` 格式、带标签但既没有定义也没有 `reads` 子句的逻辑函数，或指向不同类型的指针之间的转换（参数是 `void *` 的 `fill(&x, sizeof x)`：WP 不知道地址，因此漏掉这次写入，也会丢掉含有这种转换的标注）；
- (2) clang 的语法树中有 WP 会误读却不给警告的代码：
  - 被使用的位域（WP 不会截去放不下的值）、
  - 定义在表达式里的类型的成员（语法树不显示这种类型，该成员可能是位域）、
  - 一部分可能改变另一部分所用的值、而 C 未规定其求值顺序的表达式（`x + next(&x)`，或 `p` 指向 `len` 的类型时的 `v->data[v->len++] = *p`：请先把值读入局部变量；规则与“[求值顺序（CBMC）](gate-cbmc-c-code.zh-Hans.md#求值顺序cbmc)”行相同，但此处指针只会到达自己那种标量类型的变量，`malloc` 与每个通过指针的调用也视为改变内存）、
  - 去掉 `volatile` 的指针转换、去掉 `const` 的指针转换（仅当程序取了常量 struct 成员的地址）、
  - 循环条件或步进中的 `continue`（Frama-C 继续的是外层循环）、
  - 被后面的初始值取代且带有副作用的初始值（`{[0] = next(&x), [0] = 5}`），
  - 或指向 struct 成员的指针被存储、返回、用下标访问、移动，或传给库函数、没有函数体的函数、会用下标访问或移动它的函数，或指向下标没有写成数字的元素，`SIZE - 1` 与枚举常量也一样（`strcpy(r->tag, s)`、`char *end = &r->tag[n]`：WP 看不到越入下一个成员的访问；`r->tag[i]` 没有问题，`step` 只使用 `*p` 时的 `step(&r->count)`，以及只有一个成员或所有成员是同一种标量类型的 struct 也没有问题）。

Frama-C 还让枚举类型的常量具有该枚举的类型（没有负常量时是 `unsigned int`），而 C 中是 `int`，因此 `at` 为负时 `at < COUNT` 会变成假。可编辑文件及其包含的头文件中的枚举都只用来定义 `int` 常量时，Lean C 让 Frama-C 把它们读成 `int`。枚举被用作类型时，按两种读法 clang 必须把每个文件编译成相同的代码；否则该关卡在代码不同的函数或常量定义处以 `UNKNOWN` 结束：请写 `(int)COUNT`。证明算数之前，Frama-C 还必须确认项目写到的枚举常量与类型（[下一行](#程序文本与大小常量wp)）。

可编辑文件或受保护头文件中，不在文件作用域定义（在函数、参数列表、条件、`sizeof` 或类型转换之内定义）的枚举，或带标签的 struct、union，使该关卡以 `UNKNOWN` 结束：Frama-C 不保留这种类型的作用域，可能把外层同名的类型当成它，或给常量另一个值。请把该类型定义在函数之外。函数内不带标签的 struct、union 与 `typedef` 没有问题。两个源文件各自定义了常量相同、但类型大小或正负号不同的枚举时，该关卡也以 `UNKNOWN` 结束，因为 Frama-C 把这两个枚举读成一个类型。

受保护头文件中有 clang 会应用、而 Frama-C 可能不给警告就丢掉的词（例如属性 `cleanup`）时，该关卡也以 `UNKNOWN` 结束（见“[两个前端读法不同的词](gate-integrity.zh-Hans.md#两个前端读法不同的词)”一行）。规格要求 `unsigned-overflow` 或 `conversion`（在 `verification.checks` 或安全条款中）时，Frama-C 对无符号数的 `-x`（请写 `0u - x`）、转换为更宽无符号类型的有符号值（请先转换为 `unsigned`）、转换为可能放不下它的枚举类型的值，以及转换为放不下该枚举类型所有值的类型的枚举值（`int n = level;`；请写 `(int)(long)level`）不产生目标，因此这时会拒绝它们。

在每个规格中，它对转换为枚举类型的浮点值不产生目标，所以这也被拒绝。指向不同标量类型的指针（`char *` 与 `int *`）被视为永不指向同一块内存；也不假设任何指针参数与全局变量相互分离：函数需要时，请在契约中写 `\separated(p, &total)`。契约无法写出源文件中的 `static` 变量：请使用局部副本，最后才通过指针写入。这些形式的正确代码（例如带标签的 union）也会被拒绝。只有当每个缺口都在可编辑文件中时，证明修复才会尝试去除它们

### Frama-C 读法不同的代码（WP）

以下每一项都用 Frama-C 33.0 测得：函数的每个目标都得到证明，而编译后的函数做的是另一件事。该关卡以 `UNKNOWN` 结束，指出文件与行号并说明该改写成什么。赋给对象的条件表达式，其两个分支的共同类型会改变其中一个分支的值（`long long x; x = c ? -1 : 0u;` 在 C 中是 4294967295，在 Frama-C 中是 -1；初始值、实参与类型转换的读法正确）；或其中一个分支是浮点的和、差、积或商，而对象是整数。把浮点值转换为 typedef 或枚举类型（`(int32_t)d`：Frama-C 只对直接写出的类型检查范围，请写 `(int)d`）。

在同一个表达式中把 `+`、`-`、`*` 或 `/` 的结果转换为整数（`(int)(t + 64.0f)`、`n += 0.5`）：Frama-C 检查的是精确结果，程序转换的却是舍入后的结果，可能刚好超出该类型；请先存入变量（`float sum = t + 64.0f; n = (int)sum;`）。没有人使用其值的除法、算术运算、移位或整数转换（`10 / n;`，或 `if (10 / n > 3) LOG("x");`，其中 `LOG` 展开为 `(void)0`、像 `({ 0; })` 这样没有作用的块，或被常量关闭的调用）：Frama-C 会连同检查一起略去这个表达式。没有人使用其值的内存读取也一样，只要它位于同一个表达式的另一部分之后（`p[i++];`、`n++, p[n];`）、位置由条件选出（`p[c ? 1 : 2];`），或是 `for` 的一个步骤。

把 64 位整数转换为 `float`，或位数超过 `float` 容量的十六进制 `float` 字面量，在代码或契约中都算：两者都被舍入两次。（在契约中找不到的：由契约算出的 64 位值，例如 `(float)((1 << 24) * (1 << 38) + 1)`，以及转换为 `float` 的 typedef。）把 `float` 的变量、成员或返回值转换为 `double`（`x < 0.5`）：WP 在此把 NaN 当成数字；请写 `0.5f`，或转换 `x * 1.0f`，WP 必须为它证明 `x` 是有限的数。用列表、复合字面量或字符串初始化一个数组或 struct，而前面的指定初始化符已经设定了它的一部分（`{.b[1] = 5, .b = {1}}`）。

位于 `for behavior:` 部分之内或之后的 `loop assigns` 子句：请先为整个循环写一个。`memset` 的值不是 -128 到 127 的常量，类型也不是 `char`、`signed char` 或 `_Bool`：请传入 `(signed char)value`。契约中使用 `\sign`，或在含有 `\true` 或 `\false` 的子句中使用 `^^`。证明依赖 Frama-C 自己头文件中没有与 C 库比较过的契约（在那里负数的 `frexp` 至少是 0.5，`sqrt` 是精确的平方根；比较过的是代码常用的 `string.h` 与 `ctype.h` 函数、`abs`、`malloc`、`calloc`、`fabs`、`isfinite` 与 `isinf`；`printf`、`fprintf`、`puts`、`putchar`、`putc`、`fputs`、`fputc`、`assert`、`exit` 与 `abort` 的契约对返回值不作任何承诺，因此被接受），或在使用 `errno` 的项目中依赖输出或分配函数的契约。

把含有二维数组的值整个读出或存入（`struct grid s = *g;`、`*g = first();`、`struct pair p = {first(), 1};`、`\old(*g).m[i][j]`）：WP 会把行与列弄反；请逐个读写元素。取地址的变量声明在 `default` 标签会跳过开头的块中（例如 `switch (k) {` 与第一个标签之间）：WP 看不到它的生命期开始；请在 `switch` 之前声明它，或在标签之后另加一对大括号并在其中声明。契约中：命名 behavior 的 `ensures` 承诺 NaN 或无穷大（Frama-C 会删去整个 behavior；请用 `requires` 子句排除这些输入）、只有一个界限的范围（`p + 3 + (0 ..)` 会丢掉 3；请写出两个界限）、对多个元素使用 `\subset`（对每个 `k` 写 `\subset(p + k, s)` 则读得正确），以及对一个范围使用 `\object_pointer`。空标注（`/*@ */`、`//@`）或注释 `/*@*/` 为 `TOOL_ERROR`，因为 Frama-C 会跳过直到下一个 `*/` 的代码

### 对 WP 的更正

WP 自带的化简器在任何 prover 看到目标之前就能结束它，而其中三条规则是错的：`(n >> 1) <= 0` 被当成 `n <= 0`，`(n << 1) == (n << 2)` 在 n 为 0 时也被当成假，2^62 以上的实数得到错误的整数值。Lean C 用精确的规则取代它们：opam 随 Frama-C 安装的 OCaml 编译器（`ocamlfind`）编译模块 `leanc/data/wp/leanc_corrections.ml`，每次证明都载入它；失败时该关卡为 `TOOL_ERROR`。该模块还把每个被取地址的变量放进 WP 的内存，使得通过辅助函数返回或存储的指针所做的写入不会被漏掉；函数返回时，把该函数中这样的变量改为未知值，因为 WP 会让契约通过比变量活得更久的指针读到它最后的值；并把二维数组的一行或常量局部变量的地址先存入临时指针再传给函数，因为 WP 会把这样的一行当成与整个数组一样长，把这样的变量当成可写。最后，它把 `\forall ...; p ==> a && b` 分成两个语句交给 prover：意思相同，较容易证明

### 程序文本与大小常量（WP）

所有目标都已证明之后、重做 smoke test 之前，将每个可编辑源文件与构建比较。`clang -E` 以编译选项再读取它一次，但以 Frama-C 的机器模型与 C 库代替系统头文件，使库宏（`SIZE_MAX`、`assert`）的展开与 Frama-C 相同。项目文件的记号必须与 Frama-C 所证明的文本相同，值与类型相同但写法不同的数字除外；注释、gcc 的 `-dD` 宏行与 Frama-C 的 `assert` 中的行号不参与比较。clang 为构建读到的文本，必须与这次读取在相同的项目行上有代码，并有相同的项目 `#define` 与 `#undef` 行，因此头文件按 C 库选择的分支（`__GLIBC__`、`__has_include`）也会被发现。两次读取使用不同的 C 库，因此项目不得提供库会读取的名称。下列情况都会被拒绝：项目宏在包含用到该名称的系统头文件之前被定义或取消定义，因为它可能改变库类型（在 `<stdint.h>` 之前写 `#define __UINT16_T unsigned char`），或经由 Frama-C 头文件中的注解改变库函数的契约；`compile.defines` 中有这类头文件用到的名称；项目宏（无论在何处定义）被某个库宏用到（`#define SCHAR_MAX 3` 只对 Frama-C 改变 `CHAR_MAX`），或可由库宏拼接而成（`UINTMAX_C(W_)`）；声明了库宏所用的保留名称（局部的 `__fc_errno` 或 `__errno_location` 会对其中一个工具取代 `errno`）；以及 `#pragma pop_macro`，它在预处理文本中不留下任何一行。

特性宏与 `NDEBUG` 除外。项目文件中的注解也必须一致：clang 以该处有效的宏展开每条注解，结果必须与 Frama-C 解析到的注解相同，并位于代码中的同一位置。有差异时为 `ERROR`（`TOOL_ERROR`，附原因代码 `project_text_differs`，列在 `details.project_text`）。接着按[下面 CBMC 一行](gate-cbmc-c-code.zh-Hans.md#大小常量cbmc)的方式核对所证明的项目代码中每个 `sizeof`、`_Alignof` 与 `offsetof`：clang 从构建的文本计算值，Frama-C 必须接受自己文本的一份副本，其中每个这样的表达式都与它的值核对。

Frama-C 算出不同的常量时为 `ERROR`（`constant-agreement` 诊断）：`sizeof(va_list)` 在 clang 中为 24、在 Frama-C 中为 8。同样地，Frama-C 必须在每个源文件多一次的执行中，接受 clang 给项目的代码或契约所写到的每个枚举常量的值；枚举被用作类型时，还有该类型的大小与正负号。两者都可能不同：`enum { BACK = (OFF - FAST) / 2 }` 在 C 中是负数，对 Frama-C 是一个很大的数（请写 `(int)OFF`）；写在 `enum` 一词之前的 `packed` 只让 Frama-C 把类型变小（请写在该词之后）；`IPPROTO_MAX` 在 Frama-C 的 C 库中是另一个值。

不同时在定义所在的行以 `ERROR` 结束。其他判定都不经过这些步骤；含有 Frama-C 不套用的 `compile.flags` 的规格本来就不能是 `PROVED`，也不经过。不比较：ACSL 注解中的 `sizeof`、在 C 库检测下没有自己声明的单独注解、在编译器检测下包含的系统头文件、库宏展开成的内容、库类型的宽度与有无符号、没有以这些词写出的大小

## 完成的证明再试一次

### smoke test（WP）

WP 的 smoke test 寻找矛盾的契约、死代码或死循环：prover 推出 `false`，或控制流永远到不了该语句（例如每个分支都返回的 `switch` 之后的 `return`），就是失败，结果是 `UNKNOWN` 并指出该行。每个 smoke test 中每个 prover 有 2 秒。这是墙钟时间，繁忙的机器会削弱它，因此所有目标都证明之后，Frama-C 会为每个列出的 prover 再运行一次，这时 prover 在每个 smoke test 中有 4 秒 CPU 时间，不论实际要等多久。每次 Frama-C 运行最多 `wp.timeout_s`。这时找到的矛盾与一般 smoke test 失败一样是 `UNKNOWN`；没能及时完成的运行是 `TIMEOUT`；prover 崩溃或内存不足是 `TOOL_ERROR`。所列 prover 在这些限制内都推不出的矛盾不会被发现。因此通过之后，测试用例会在 Frama-C 的 E-ACSL 所做的构建中再运行一次，在每次调用目标函数时计算 `requires` 子句。

`PROVED` 的 assumptions 会列出以所有子句皆为真的方式调用它的用例，或写明 `precondition NOT witnessed` 与原因：某个子句为假、E-ACSL 无法计算它（试过的 30 个普通契约中能处理 24 个）或把自己的结果标为不确定（调用了它没有模型的库函数之后，例如 `strtol` 或 `fgets`）、没有沙箱，或规格没有测试用例。这只是给读者的证据，从不改变判定

### 原生运行（WP）

证明也可能是错的：Frama-C 的化简器与它的 C 模型都有错误。因此在给出 `PROVED` 之前，而且只在允许执行不受信任代码时（沙箱），Lean C 会自己调用目标函数最多 1,000 次；输入依参数类型产生：小的数、类型的极限值、代码中的常数、随机值，以及可能互相重叠的内存块。每次调用时由 Frama-C 的 E-ACSL 计算契约与其他标注，第二个构建再以 AddressSanitizer 与 UndefinedBehaviorSanitizer 执行同样的调用。只有满足每个 `requires` 子句的调用才算数。若这样的调用或某个测试案例使已证明的子句为假，或因 sanitizer 报告而停止，结果是 `UNKNOWN`：信息说明证明与编译后的程序不一致，并指出输入与子句。

已知 E-ACSL 会读错少数项，例如 `assumes` 子句中的 `0.1f`。若该子句、某个 `requires` 子句或某个定义含有这种项，这次不一致就不算数，`assumptions` 会写明。否则判定不变；`assumptions` 写明执行了多少次调用、E-ACSL 计算了多少个 `ensures` 子句，或为什么没有调用（Lean C 无法产生的参数，例如不完整的结构体，或 E-ACSL 不支持的 `requires` 子句）。这需要几秒钟
