# The `wp` gate (Frama-C/WP)

[README](../README.md) · **English** · [简体中文](gate-wp.zh-Hans.md) · [繁體中文](gate-wp.zh-Hant.md)

The `wp` gate proves with Frama-C/WP that the code fulfils a contract written in ACSL, for every input that the contract allows. It is the only way to the status `PROVED`. This page explains what to install, which C code WP does not model exactly and what the gate does about it, and how a finished proof is tried out before it counts.

These rules close ways in which a gate could pass code that was not really checked; the gaps that remain are listed under [Limitations](limitations.md). None of them can turn a failure into a success.

Each section was a row of one table, so the texts call the sections "rows"; a link shows which one is meant.

Contents:

- [Installing it](#installing-it)
  - [Frama-C/WP + ACSL](#frama-cwp--acsl)
- [What is checked before a proof counts](#what-is-checked-before-a-proof-counts)
  - [Entered files (WP)](#entered-files-wp)
  - [Model gaps (WP)](#model-gaps-wp)
  - [Code that Frama-C reads differently (WP)](#code-that-frama-c-reads-differently-wp)
  - [Corrections of WP](#corrections-of-wp)
  - [Program text and size constants (WP)](#program-text-and-size-constants-wp)
- [A finished proof is tried out](#a-finished-proof-is-tried-out)
  - [Smoke tests (WP)](#smoke-tests-wp)
  - [Native runs (WP)](#native-runs-wp)

## Installing it

### Frama-C/WP + ACSL

**Install**: `sudo apt-get install -y opam z3 cvc5 && opam init -y && opam install -y frama-c alt-ergo` (Ubuntu's `frama-c-base` has no WP)

**Spec**: ACSL contract in a protected header, gate `wp`

**Status effect**: only route to `PROVED`; proof repair lets the AI add loop invariants

## What is checked before a proof counts

### Entered files (WP)

Frama-C preprocesses with `gcc -E -C`, then `sources.include_dirs` as `-I`, then Frama-C's own arguments (its machine model, its libc, `compile.defines`), so neither the snapshot root (`-I.`) nor Frama-C's libc is searched before the project's include directories. Frama-C keeps its preprocessed texts, and for each editable source the gate compares them with clang's include trace as for CBMC, except that only snapshot files are compared: Frama-C reads its own libc in place of the system headers, so a file outside the snapshot cannot be matched with clang's. A project file of the unit with `#elifdef` or `#elifndef` (Frama-C's gcc `-std=c11` ignores them) is `ERROR`.

A missing text or any difference is `ERROR` (`TOOL_ERROR`) before the proof results are read: for example a header gcc skips, a project header named like one Frama-C's libc includes internally (`include/strings.h`, which Frama-C's `string.h` includes), or a path through `/proc` or `/dev`. Comments are blanked in both texts first (gcc `-C` keeps them, so a comment line could look like a linemarker), without joining lines that end in a backslash. A snapshot file whose name starts with `__fc_` (the prefix of Frama-C's own headers, such as `__fc_machdep.h`) is `ERROR`, because the project's include directories now come first.

A project path with a character other than letters, digits and `_ . / + - @ ,` (a space, a quote or another shell character) is `ERROR` before Frama-C runs: Frama-C passes its temporary directory unquoted to the preprocessor command. Frama-C then re-lexes its preprocessed text for the annotation pass and parses the result (the kept `.pp` file). Every line outside ACSL annotations and gcc's `-dD` macro lines must be the same there, or the gate is `ERROR`: Frama-C's pass treats a `#define` whose last token is a backslash, or a `#define` in the middle of a line, as a macro and drops the code it joins to it. Annotations are delimited as Frama-C's C parser reads the `.pp` (a `//@` annotation ends at its line, a `/*@` one at the first `*/`), not as the annotation pass reads them, and a string or character literal that does not end on its line is `ERROR`: the pass carries an open quote in a `//@` annotation into the following lines of code.

### Model gaps (WP)

WP's model of C is not exact, so a wrong function can have every goal proved. The gate ends `UNKNOWN`, names file and line (a few of Frama-C's warnings have none) and says what to change when

- (1) Frama-C prints a warning that is not on Lean C's list of harmless ones, for example a union member access (`[wp:union]`: WP does not model that the members share memory), an attribute it ignores, a `printf` format that is not a literal, a labelled logic function without a definition or `reads` clause, or a conversion between pointers to different types (`fill(&x, sizeof x)` with a `void *` parameter: WP does not know the address, so it loses the write, and it drops an annotation with such a cast);
- or (2) clang's syntax tree shows code that WP misreads without a warning:
  - a used bit-field (WP does not cut off a value that does not fit),
  - a member of a type that is defined inside an expression (the tree does not show such a type, so the member could be a bit-field),
  - an expression of which one part may change what another part uses, in an order that C leaves open (`x + next(&x)`, or `v->data[v->len++] = *p` when `p` points to the type of `len`: read the value into a local variable first; the rule is the one of the row [`order of evaluation (CBMC)`](gate-cbmc-c-code.md#order-of-evaluation-cbmc), but here a pointer reaches only variables of its own scalar type, and `malloc` and every call through a pointer count as changing memory),
  - a pointer conversion that drops `volatile`, or one that drops `const` when the program takes the address of a constant struct member,
  - a `continue` in the condition or step of a loop (Frama-C continues the loop around it),
  - an initializer with a side effect that a later one overrides (`{[0] = next(&x), [0] = 5}`),
  - or a pointer to a struct member that is stored, returned, indexed, moved, or passed to a library function, to a function without a body, or to one that indexes or moves it, or that points to an element whose index is not written as a plain number, `SIZE - 1` and enumeration constants included (`strcpy(r->tag, s)`, `char *end = &r->tag[n]`: WP does not see an access that runs into the next member; `r->tag[i]` is fine, and so are `step(&r->count)` when `step` only uses `*p`, and a struct with one member or whose members all have one scalar type).

Frama-C also gives a constant of an enum type the type of the enum, `unsigned int` when none is negative, where C has `int`, so for a negative `at` the condition `at < COUNT` would be false. When every enum of the editable files and of the headers they include only defines `int` constants, Lean C tells Frama-C to read them as `int`. When an enum is used as a type, clang must compile each file to the same code with both readings; otherwise the gate ends `UNKNOWN` at the function, or at the definition of the constant, that differs: write `(int)COUNT`. Before a proof counts, Frama-C must also confirm the enum constants and types that the project names ([next row](#program-text-and-size-constants-wp)).

An enum, or a struct or union with a tag, that is defined anywhere but at file scope (inside a function, a parameter list, a condition, `sizeof` or a cast), in an editable file or a protected header, ends the gate `UNKNOWN`: Frama-C does not keep the scope of such a type, so it can take an outer type of the same name for it, or give a constant another value. Define the type outside the function. A struct or union without a tag and a `typedef` inside a function are fine. Two sources that define enums with the same constants and with types of different sizes or signs end it `UNKNOWN` too, because Frama-C reads the two enums as one type.

A word in a protected header that clang applies and Frama-C may drop without a warning, such as the attribute `cleanup`, ends the gate `UNKNOWN` too (row "[words the two front ends read differently](gate-integrity.md#words-the-two-front-ends-read-differently)"). If the spec asks for `unsigned-overflow` or `conversion` (in `verification.checks` or a safety clause), Frama-C makes no goal for `-x` of an unsigned `x` (write `0u - x`), for a signed value converted to a wider unsigned type (convert to `unsigned` first), for a value converted to an enum type that may not hold it, and for an enum value converted to a type that does not hold every value of the enum type (`int n = level;`; write `(int)(long)level`), so these are refused then.

In every spec it makes no goal for a floating-point value converted to an enum type, so this is refused too. Pointers to different scalar types (`char *` and `int *`) are taken never to reach the same memory, and no pointer argument is assumed to be apart from a global variable: write `\separated(p, &total)` in the contract when the function needs it. A contract cannot name a `static` variable of the source file: use a local copy and write through the pointer last. Honest code of these shapes, such as a tagged union, is refused too. Proof repair tries to remove a gap only when every one is in an editable file

### Code that Frama-C reads differently (WP)

Each of these was measured with Frama-C 33.0: every goal was proved for a function that does something else when it is compiled. The gate ends `UNKNOWN` at the file and line and says what to write instead. A conditional expression assigned to an object when the common type of its two arms changes the value of one (`long long x; x = c ? -1 : 0u;` is 4294967295 in C and -1 for Frama-C; an initializer, an argument and a cast are read correctly), or when an arm is a floating-point sum, difference, product or quotient and the object an integer. A floating-point value converted to a typedef or an enum type (`(int32_t)d`: Frama-C checks the range only for a type that is written out, so write `(int)d`).

The result of `+`, `-`, `*` or `/` converted to an integer in the same expression (`(int)(t + 64.0f)`, `n += 0.5`): Frama-C checks the exact result, the program converts the rounded one, which can be just outside the type; store it in a variable first (`float sum = t + 64.0f; n = (int)sum;`). A division, an arithmetic operation, a shift or a conversion to an integer whose value nobody uses (`10 / n;`, `if (10 / n > 3) LOG("x");` where `LOG` expands to `(void)0`, to a block without an effect such as `({ 0; })`, or to a call that a constant switches off): Frama-C leaves the expression out together with its check. The same goes for a read of memory that nobody uses, if it follows another part of its expression (`p[i++];`, `n++, p[n];`), stands at a chosen place (`p[c ? 1 : 2];`) or is a step of a `for`.

A 64-bit integer converted to `float`, or a hexadecimal `float` literal with more digits than a `float` holds, in the code or in a contract: both are rounded twice. (Not found in a contract: a 64-bit value that the contract computes, such as `(float)((1 << 24) * (1 << 38) + 1)`, and a conversion to a typedef of `float`.) A `float` variable, member or result converted to `double` (`x < 0.5`): WP takes a NaN for a number there; write `0.5f`, or convert `x * 1.0f`, for which WP has to prove that `x` is finite. A list, a compound literal or a string that initializes an array or structure of which an earlier designator already set a part (`{.b[1] = 5, .b = {1}}`).

A `loop assigns` clause in or behind a `for behavior:` part: write one for the whole loop first. `memset` with a value that is not a constant from -128 to 127 and not of type `char`, `signed char` or `_Bool`: pass `(signed char)value`. A contract with `\sign`, or with `^^` in a clause that also has `\true` or `\false`. A proof that rests on a contract of Frama-C's own headers that was not compared with the C library (there `frexp` of a negative number is at least 0.5 and `sqrt` is the exact root; the compared ones are the functions of `string.h` and `ctype.h` that code usually calls, `abs`, `malloc`, `calloc`, `fabs`, `isfinite` and `isinf`; those of `printf`, `fprintf`, `puts`, `putchar`, `putc`, `fputs`, `fputc`, `assert`, `exit` and `abort` are accepted because they promise nothing about a result), or on one of the output or allocation functions in a project that uses `errno`.

A value that holds an array of arrays, read or stored as a whole (`struct grid s = *g;`, `*g = first();`, `struct pair p = {first(), 1};`, `\old(*g).m[i][j]`): WP mixes up its rows and columns; read and store the cells one by one. The address of a variable that is declared in a block whose start a `default` label jumps past, for example between `switch (k) {` and its first label: WP does not see its life begin; declare it before the `switch`, or in braces of its own behind the label. In a contract: a named behavior whose `ensures` promises a NaN or an infinity (Frama-C removes the whole behavior; exclude its inputs with a `requires` clause), a range with one bound (`p + 3 + (0 ..)` loses the 3; write both bounds), `\subset` of more than one element (`\subset(p + k, s)` for each `k` is read right), and `\object_pointer` of a range. An empty annotation (`/*@ */`, `//@`) or the comment `/*@*/` is `TOOL_ERROR`, because Frama-C skips the code up to the next `*/`

### Corrections of WP

WP's own simplifier closes a goal before any prover sees it, and three of its rules are wrong: `(n >> 1) <= 0` counted as `n <= 0`, `(n << 1) == (n << 2)` as false also for 0, and a real number of 2^62 or more got a wrong integer value. Lean C replaces them with exact ones: the OCaml compiler that opam installed with Frama-C (`ocamlfind`) builds the module `leanc/data/wp/leanc_corrections.ml`, and every proof run loads it; if that fails, the gate ends `TOOL_ERROR`. The module also keeps every variable whose address is taken in WP's memory, so that a write behind a pointer that a helper returned or stored is seen; it gives such variables of a function unknown values when the function returns, because WP would let a contract read the last value through a pointer that outlives them; and it hands a row of a two-dimensional array or the address of a constant local variable to a function through a temporary pointer, because WP takes such a row to be as long as the whole array and such a variable to be writable. Last, it gives the provers `\forall ...; p ==> a && b` as two statements, which mean the same and are easier to prove

### Program text and size constants (WP)

When every goal is proved, and before the smoke tests are repeated, each editable source is compared with the build. `clang -E` reads it once more with the compile options, but with Frama-C's machine model and C library in place of the system headers, so that library macros (`SIZE_MAX`, `assert`) expand as they do for Frama-C. The tokens of project files must equal those of the text Frama-C proved, apart from numbers written differently with the same value and type; comments, gcc's `-dD` macro lines and the line number in Frama-C's `assert` are left out. The text clang reads for the build must print code on the same project lines, and have the same project `#define` and `#undef` lines, as that reading, so a header branch on the C library (`__GLIBC__`, `__has_include`) is found as well.

The two readings use different C libraries, so the project must not supply a name that a library reads. Refused are: a project macro defined or undefined above the include of a system header that names it, because it can change a library type (`#define __UINT16_T unsigned char` above `<stdint.h>`) or, through the annotations in Frama-C's headers, a library contract; a `compile.defines` entry that such a header names; a project macro anywhere that a library macro names (`#define SCHAR_MAX 3` changes `CHAR_MAX` for Frama-C only) or can paste together (`UINTMAX_C(W_)`); a declaration of a reserved name that a library macro uses (a local `__fc_errno` or `__errno_location` takes over `errno` for one tool); and `#pragma pop_macro`, which leaves no line in the preprocessed text.

Feature-test macros and `NDEBUG` are allowed. The annotations of project files must agree too: clang expands each of them with the macros it has at that place, and the result must equal the annotation Frama-C parsed, at the same place in the code. A difference is `ERROR` (`TOOL_ERROR`, with the reason code `project_text_differs`, listed in `details.project_text`). Every `sizeof`, `_Alignof` and `offsetof` in the proved project code is then checked as in [the CBMC row below](gate-cbmc-c-code.md#size-constants-cbmc): clang computes the values from the build's text, and Frama-C has to accept its own text with every such expression tested against its value.

A constant Frama-C computes differently is `ERROR` (a `constant-agreement` diagnostic): `sizeof(va_list)` is 24 for clang and 8 for Frama-C. In the same way Frama-C has to accept, in one more run per source, the value clang gives each enum constant that the code or a contract of the project names and, when an enum is used as a type, the size and sign of the type. Both can differ: `enum { BACK = (OFF - FAST) / 2 }` is negative in C and a large number for Frama-C (write `(int)OFF`), `packed` in front of the word `enum` makes the type smaller for Frama-C only (write it after the word), and `IPPROTO_MAX` has another value in Frama-C's C library.

A difference is `ERROR` at the line of the definition. Every other verdict is reached without these steps, and so is the result of a spec with `compile.flags` that Frama-C does not apply, which cannot be `PROVED` anyway. Not compared: `sizeof` in ACSL annotations, an annotation without a declaration of its own under a C library test, a system header included under a compiler test, what a library macro expands to, the width and signedness of a library type, a size no such word spells

## A finished proof is tried out

### Smoke tests (WP)

WP smoke tests look for a contradictory contract, dead code or dead loops: a smoke test fails when a prover derives `false`, or when the control flow never reaches its statement (a `return` after a `switch` whose every branch returns); the result is `UNKNOWN` and names the line. Each prover gets 2 s per smoke test. These are wall-clock seconds, so a busy machine weakens them; therefore, once every goal is proved, Frama-C runs once more for each listed prover, which now gets 4 s of CPU time per smoke test, however long that takes. Every Frama-C run may take `wp.timeout_s`. A contradiction found there is `UNKNOWN` too, a run that does not finish in time is `TIMEOUT`, and a prover that crashes or runs out of memory is `TOOL_ERROR`. A contradiction that no listed prover derives within these limits is not found.

Therefore, after a pass, the test cases run once more in a build made by Frama-C's E-ACSL, which evaluates the `requires` clauses at each call of the target. The `PROVED` assumptions name the cases that call it with every clause true, or say `precondition NOT witnessed` and why: a clause was false, E-ACSL cannot evaluate it (it covered 24 of 30 ordinary contracts tried) or marks its result as unsure (after a call of a library function it does not model, such as `strtol` or `fgets`), there is no sandbox, or the spec has no test cases. This is evidence for the reader and never changes the verdict

### Native runs (WP)

A proof can be wrong: Frama-C's simplifier and its model of C have errors. So before `PROVED`, and only where untrusted code may run (sandbox), Lean C calls the target itself up to 1,000 times, with inputs made from the parameter types: small numbers, limits, constants of the code, random values, and blocks of memory that may overlap. Frama-C's E-ACSL evaluates the contract and the other annotations during each call, and a second build runs the same calls with AddressSanitizer and UndefinedBehaviorSanitizer. Only calls that satisfy every `requires` clause count. If such a call, or a test case, makes a proved clause false or stops with a sanitizer report, the result is `UNKNOWN`: the message says that the proof and the compiled program disagree, and names the input and the clause.

A few terms are known to be read wrongly by E-ACSL, for example `0.1f` in an `assumes` clause. A disagreement does not count if the clause, a `requires` clause or a definition holds such a term, and `assumptions` says so. Otherwise the verdict stays; `assumptions` says how many calls ran and how many `ensures` clauses E-ACSL evaluated, or why no call ran (a parameter Lean C cannot make, such as an incomplete struct, or a `requires` clause that E-ACSL does not support). This takes a few seconds
