# `sanitizer` 关卡

[README](../README.zh-Hans.md) · [English](gate-sanitizer.md) · **简体中文** · [繁體中文](gate-sanitizer.zh-Hant.md)

`sanitizer` 关卡把已批准的测试驱动程序与可编辑代码一起编译，并在沙箱中以 AddressSanitizer、UndefinedBehaviorSanitizer 与 LeakSanitizer 运行每个测试用例。它只报告测试所走路径上的错误。本页说明测试程序如何构建、泄漏检查看不到什么，以及内存泄漏时附带的额外证据。

目录：

- [测试程序如何构建](#测试程序如何构建)
  - [sanitizer 构建](#sanitizer-构建)
- [泄漏检查看不到什么](#泄漏检查看不到什么)
  - [内存检查的局限](#内存检查的局限)
- [泄漏的块在哪里丢失：`ownership_trace`](#泄漏的块在哪里丢失ownership_trace)

## 测试程序如何构建

### sanitizer 构建

测试、所有权追踪和 Lean 向量的构建都在 `compile.flags` 之后加上 `-fno-builtin -fno-optimize-sibling-calls`，这样 clang `-O1` 无法删除未使用的分配（`malloc`、`strdup`、`aligned_alloc`、C++ `new`），也无法删除包装函数的栈帧。`compile.defines` 或 `compile.flags` 含 `NDEBUG` 时，测试驱动程序与 Lean 向量驱动程序在这些选项之后以 `-UNDEBUG` 编译，否则它们的 `assert()` 什么也不检查；可编辑源文件仍保留 `NDEBUG`。如果受保护头文件因此对驱动程序与对受测文件有不同的代码，或驱动程序用到的宏有不同的定义，该关卡为 `INCONCLUSIVE`。

项目文件自己定义 `NDEBUG`，因而改变驱动程序的某一行、或它会执行到的受保护头文件函数的某一行时（那里的 `assert()` 什么也不检查）也一样：请移除该 `#define`，或在它之后、`#include <assert.h>` 之前写 `#undef NDEBUG`。检测代码与 `-fno-builtin` 也会改变优化器所做的事：clang 18.1.3 从 `-O1` 起把 `*low = word; return word > 1 ? size : 1;` 编译错，在这些构建中却不会。因此所有测试案例都通过之后，sanitizer 关卡用 compile 关卡的目标文件（`language.standard`、`compile.flags` 与 `compile.defines` 原样，没有 sanitizer）和以同样选项编译的驱动程序把它们全部再运行一次；Lean 测试向量也在那里再运行一次。

只在那里失败的案例是测试失败（“in the project's own build”，规则 `own-build-...`）：没有任何 sanitizer 报告的未定义或未指定行为，或编译器的错误；请换一种写法（`word < 2 ? 1 : size`）或改变优化级别。没有优化级别时，这个程序可能比带 sanitizer 的程序（`-O1`）慢，因此每个案例有六倍的 `timeout_s`。它以 SIGILL 结束时，可能是这台处理器没有 `-march=skylake-avx512` 之类选项所允许的指令。`tests.memory_mb` 限制它的整个地址空间；需要 sanitizer 运行时函数的驱动程序会与该运行时链接

## 泄漏检查看不到什么

### 内存检查的局限

`limitations` 列出泄漏检查看不到的部分；只有关卡得出判定（`PASS` 或 `FAIL`）的检查才算数。LeakSanitizer 只报告不可达的块。没有 CBMC `memory-leak` 判定时，只在测试路径上检查泄漏。CBMC 不检查对齐、严格别名、`restrict`、由空指针算出而没有访问的地址（`&p->m`），也不检查 Lean C 不知道指针来自哪个数组时、在同一分配内子对象之间的溢出（程序把指针存放在内存中、转换为结构体指针，或经由函数指针传递；`p->a[i]`、`q = p->a; q[i]` 与库函数调用会被检查，经由参数或函数返回值也一样）

## 泄漏的块在哪里丢失：`ownership_trace`

C 项目出现 LeakSanitizer 失败时，`ownership_trace` 保存对该泄漏测试用例做插桩重放得到的证据。它不参与判定。C++ 测试程序不追踪。如果某个测试用例的程序从第二个线程、从一个以上的进程（fork）、或从继承了追踪环境的被追踪程序映像的第二次启动中调用被追踪代码或被追踪的分配函数，或者在追踪运行时忙碌时于信号处理函数中执行被追踪代码，`details["ownership_trace"]` 中只会有一条说明而没有证据。fork 出的子进程只有在它是唯一调用过被追踪代码或 `malloc`/`calloc`/`realloc`/`free` 的进程时才保留证据：父进程在 fork 之前或之后做过这类调用就会失去证据。检测不到的情况：从不调用被追踪代码或被追踪分配函数的线程或子进程、去掉追踪环境后程序映像的第二次启动，以及在运行时空闲时执行的信号处理函数。内容如下：

- `allocation`：配置点。
- `released_at`：同一配置点的内存在其他路径上被释放的位置。
- `loss` 与 `function`：最后一个引用消失时间的上界。只有在某次检查中被列为 Direct 泄漏才算证据；LeakSanitizer 的扫描是保守的，扫描中仍找到看似指针的值并不能证明任何事。`loss` 是以下之一：
  - `lost-during-call`：该内存在调用 `function` 期间分配，且在 `function` 返回前已不可达，所以是在 `function` 或其被调用者中遗失的。这是唯一的强结论。
  - `unreachable-by-return`：`function` 不在分配时的调用栈上，到它即将返回时已没有任何引用。这不说明是在哪里遗失的。
  - `unreachable-by-next-event`：在 `function` 返回后的第一个被追踪事件之前，于 `function` 或其调用者中遗失。如果之后没有被追踪事件，则是在程序结束前遗失；只有当该内存是在这次 `function` 调用期间分配时才会这样判断。
  - `not-localised`：程序结束前没有任何检查发现它不可达。仍会报告 `released_at`。
- `returned_to`：`function` 返回到的调用点；被内联的函数，或从程序映像之外被调用的函数（例如由 libc 调用的 `qsort` 比较函数）不提供。经由内联辅助函数的递归也可能使它缺失。

`details["ownership_trace"]["cases"]` 说明某个失败为什么没有证据。由 `malloc`、`calloc`、`realloc` 以外的分配函数（例如 `strdup`、`aligned_alloc`、`posix_memalign`、`getline`、`asprintf`）分配的泄漏内存不被追踪；这种泄漏会得到说明 "direct leak(s) whose allocation the trace did not record"。在由库代码调用的回调（例如 `qsort` 比较函数）中发生的泄漏，只会匹配到分配调用栈从该回调出发、可经过可编辑的调用者、再进入项目之外栈帧的失败。同一行上两个这样的泄漏如果证据不同，会得到 "conflicting evidence; none attached"。分配调用栈在 20 帧处被截断的失败，只有在该测试用例的每个 direct 泄漏都被追踪并搜索过时，才能按可见的栈帧匹配；这时说明为 "attached (its allocation stack is cut at 20 frames; matched by the visible frames only)"。同一行上来自多层递归的泄漏会被当作同一个被追踪的分配，因此证据描述的可能是另一层调用，而不是该失败自己的那块内存。loss 标签来自 LeakSanitizer 的可达性检查，它对栈的扫描是保守的，所以栈上残留的旧值可能使标签晚于真正的遗失点。

修复 prompt 会以明确标签显示同样的证据。它不会指出执行的是哪一行 `return`。被测代码运行在被追踪的进程中，因此它能伪造或隐藏这些证据（例如通过继承的文件描述符向追踪日志追加行，关闭该描述符后重新打开同一个编号，或在 stderr 输出探针标记、追踪运行时的失败标记或形似 LeakSanitizer 的行）：证据可能因此错误或缺失，但判定不受影响。
