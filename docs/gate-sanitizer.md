# The `sanitizer` gate

[README](../README.md) · **English** · [简体中文](gate-sanitizer.zh-Hans.md) · [繁體中文](gate-sanitizer.zh-Hant.md)

The `sanitizer` gate compiles the approved test driver with the editable code and runs every test case in a sandbox, under AddressSanitizer, UndefinedBehaviorSanitizer and LeakSanitizer. It reports only errors on the paths that the tests take. This page explains how the test programs are built, what the leak checks cannot see, and the extra evidence that you get for a memory leak.

Contents:

- [How the test programs are built](#how-the-test-programs-are-built)
  - [Sanitizer builds](#sanitizer-builds)
- [What the leak checks cannot see](#what-the-leak-checks-cannot-see)
  - [Memory limitations](#memory-limitations)
- [Where a leaked block was lost: `ownership_trace`](#where-a-leaked-block-was-lost-ownership_trace)

## How the test programs are built

### Sanitizer builds

The test, ownership-trace and Lean vector builds add `-fno-builtin -fno-optimize-sibling-calls` after `compile.flags`, so clang `-O1` cannot delete unused allocations (`malloc`, `strdup`, `aligned_alloc`, C++ `new`) or the frames of wrapper functions. With `NDEBUG` in `compile.defines` or `compile.flags` the test driver and the Lean vector driver are compiled with `-UNDEBUG` behind these options, because their `assert()` calls would check nothing; the editable sources keep `NDEBUG`. The gate is `INCONCLUSIVE` if a protected header then has other code for the driver than for the tested files, or another definition of a macro that the driver uses. It also is if a project file defines `NDEBUG` itself and so changes a line of the driver, or of a function of a protected header that it can come to (an `assert()` there checks nothing): remove that `#define`, or write `#undef NDEBUG` behind it and in front of `#include <assert.h>`.

Instrumentation and `-fno-builtin` also change what the optimiser does: clang 18.1.3 translates `*low = word; return word > 1 ? size : 1;` wrongly from `-O1` on, but not in these builds. So where every test case has passed, the sanitizer gate runs them all again with the object files of the compile gate (`language.standard`, `compile.flags` and `compile.defines` as they are, no sanitizers) and the driver compiled with the same options; the Lean test vectors run there again too. A case that fails only there is a test failure ("in the project's own build", rules `own-build-...`): undefined or unspecified behaviour that no sanitizer reports, or a fault of the compiler; write the code in another way (`word < 2 ? 1 : size`) or change the optimisation level. Without an optimisation level this program can be slower than the one with sanitizers (`-O1`), so a case gets six times its `timeout_s`. Where it ends with SIGILL, this processor may lack an instruction that an option such as `-march=skylake-avx512` allows. `tests.memory_mb` limits its whole address space; a driver that needs a function of the sanitizer runtime is linked with it

## What the leak checks cannot see

### Memory limitations

`limitations` lists what the leak checks could not see; a check counts only when its gate reached a verdict (`PASS` or `FAIL`). LeakSanitizer reports only unreachable blocks. Without a CBMC `memory-leak` verdict, leaks are checked only on the test paths. CBMC does not check alignment, strict aliasing, `restrict`, an address computed from a null pointer without an access (`&p->m`), or overflows between sub-objects of one allocation where Lean C does not know the array that the pointer comes from (the program keeps the pointer in memory, casts it to a struct pointer or passes it through a function pointer; `p->a[i]`, `q = p->a; q[i]` and library calls are checked, also through a parameter or the result of a function)

## Where a leaked block was lost: `ownership_trace`

For a LeakSanitizer failure in a C project, `ownership_trace` holds evidence from an instrumented replay of the leaking test case. It is never part of the verdict. C++ test programs are not traced. A test case whose program calls traced code or the traced allocators from a second thread or from more than one process (fork), or from a second start of the traced program image that inherits the trace environment, or runs traced code in a signal handler while the trace runtime is busy, gets a note in `details["ownership_trace"]` instead of evidence. A forked child keeps its evidence only when it is the only process that ever calls traced code or `malloc`/`calloc`/`realloc`/`free`: a parent that makes such a call before or after the fork loses it. Not detected: a thread or child process that never calls traced code or the traced allocators, a second start of the program image with the trace environment removed, and a signal handler that runs while the runtime is idle. It contains:

- `allocation`: the allocation site.
- `released_at`: where allocations from that site are freed on other paths.
- `loss` and `function`: an upper bound on when the last reference disappeared. Only a probe that lists the block as a Direct leak counts as evidence; a scan that still finds a pointer-like word proves nothing, because LeakSanitizer scans conservatively. `loss` is one of:
  - `lost-during-call`: the block was allocated during the call to `function` and was already unreachable before `function` returned, so it was lost in `function` or a callee. This is the only strong claim.
  - `unreachable-by-return`: no reference remained by the time `function` (not on the allocation stack) was about to return. This says nothing about where the block was lost.
  - `unreachable-by-next-event`: the block was lost in `function` or its caller before the first traced event after `function` returned. If no traced event followed, it was lost before the program exited; this is claimed only when the block was allocated during that call of `function`.
  - `not-localised`: no probe found the block unreachable before the program exited. `released_at` is still reported.
- `returned_to`: the call site `function` returned to. It is omitted when the callee was inlined or was called from outside the program image (for example a `qsort` comparator called by libc). Recursion through an inlined helper can also drop it.

`details["ownership_trace"]["cases"]` says why a failure has no evidence. Leaked blocks from allocators other than `malloc`, `calloc` and `realloc` (for example `strdup`, `aligned_alloc`, `posix_memalign`, `getline`, `asprintf`) are not traced; such a leak gets the note "direct leak(s) whose allocation the trace did not record". A leak in a callback called by library code (for example a `qsort` comparator) is matched only to a failure whose allocation stack passes from the callback, possibly through editable callers, into a frame outside the project. Two such leaks at the same line with different evidence give "conflicting evidence; none attached".

A failure whose allocation stack is cut at 20 frames can match by its visible frames only when every direct leak of the test case was traced and searched; its note then says "attached (its allocation stack is cut at 20 frames; matched by the visible frames only)". Leaks at the same line from several recursion depths are treated as one traced allocation, so the evidence can describe a different invocation than the failure's own block. Loss labels come from LeakSanitizer reachability checks, which scan the stack conservatively, so a stale stack value can make a label later than the true loss point.

The repair prompt shows the same evidence with an explicit label. It does not identify which `return` statement ran. The code under test runs in the traced process, so it can forge or suppress this evidence (for example by appending lines to the trace log through its inherited file descriptor, by closing that descriptor and reopening the same number, or by printing probe markers, trace-runtime failure markers or LeakSanitizer-shaped lines on stderr): the evidence can then be wrong or missing, but the verdict is not affected.
