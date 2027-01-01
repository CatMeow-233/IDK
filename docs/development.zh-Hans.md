# 开发 Lean C

[README](../README.zh-Hans.md) · [English](development.md) · **简体中文** · [繁體中文](development.zh-Hant.md)

本页写给修改 Lean C 本身的人。它列出源代码的规则、各个包、修改之后与合并之前要运行的检查，以及完整测试套件需要的工具。

目录：

- [源代码的规则](#源代码的规则)
- [包](#包)
- [检查](#检查)
- [示例](#示例)
- [回归语料](#回归语料)
- [合并闸门](#合并闸门)
- [完整测试套件需要的工具](#完整测试套件需要的工具)

## 源代码的规则

规则声明在 [`constraints.toml`](../constraints.toml) 中。它的作用相当于 yarn 项目里的 constraints 文件，是唯一的规则来源。`python -m scripts.constraints` 检查这些规则，`tests/test_architecture.py` 运行的是同一个引擎。agent 指令写在 [`CLAUDE.md`](../CLAUDE.md)（处处适用的规则）和 [`.claude/rules/`](../.claude/rules)（各组模块的规则）中；`CLAUDE.md` 的分层区块由 `constraints.toml` 自动生成。

- 严格的单向分层、无环的模块图，且只允许顶层 import：
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  共享代码往下层移。包的 `__init__` 只能 re-export 自己的子模块。
- `leanc/`、`tests/`、`scripts/` 中不得有注释或 docstring，`tests/` 或 `scripts/` 下的 `fixtures/` 目录除外。意图要用名称、常量、Enum 与 frozen dataclass 表达。
- 不得有 bare/`Exception`/`BaseException` handler（唯一的例外是 `leanc/cli.py` 的 `main()` 中的 `except Exception` / `except BaseException`，它以 exit 70 结束；那里同样不允许 bare `except:`），也不得吞掉异常。
- 每个 `.py` 文件最多 600 行（`fixtures/` 目录同样除外）。

## 包

| 包 | 职责 |
|---|---|
| `foundation` | 状态、数据模型、原因代码、inductive 范围文本、错误、哈希、凭证遮蔽、工作区（路径/符号链接安全）、沙箱、`run_command`（只接受 argv、资源限制） |
| `specs` | 规格 schema、加载、哈希、批准与账本 |
| `lang` | C / C++ / Lean lexer、循环子句文法 |
| `rules` | 关卡与修复策略共用的纯函数信任规则（C、C++、ACSL、Lean、预处理器、循环契约与循环位置） |
| `toolchain` | 工具探测、CPROVER 版本锁定、`BackendContext` |
| `reports` | JSON / Markdown 输出 |
| `llm` | provider 接口、mock、OpenAI 兼容、prompts、响应解析 |
| `backends` | 各关卡：clang、analyzer、integrity、sanitizer、cbmc、inductive、counterexample、wp、lean |
| `repair` | 应用补丁（fuzz 0）、生成与修复策略 |
| `pipeline` | 验证控制器、原因代码、生成、修复循环及其 inductive 防护、doctor、配置、命令实现 |
| `cli.py` | 只有 argparse 与 `main` |

## 检查

检查：

```bash
python -m scripts.constraints                       # 检查 constraints.toml 的全部规则；有违规时 exit 1；支持 --json
python -m scripts.constraints --fix                 # 仅在 AST 不变时删除注释/docstring；重新生成 CLAUDE.md 的分层区块
python scripts/affected_tests.py --run              # 修改后：选出相对于 HEAD 的改动可能影响的测试（import 图、fixture 与示例数据；无法归属的路径则跑全部测试），用 scripts.sharded_suite 运行
python scripts/affected_tests.py --base main --run  # 整个分支
python -m scripts.glibc_names                       # 用本机的 glibc 头文件和共享库检查 leanc/rules/glibc_names.py；--fix 重写它
python -m scripts.sharded_suite                     # 用多个 pytest 进程运行全部测试（--jobs N，默认为 CPU 数）；可用测试文件作参数缩小范围
python -m scripts.merge_gate                        # 创建或合并 PR 之前运行；会运行全部测试和每个示例，请预留充足时间
python -m scripts.corpus                            # 回归语料：tests/fixtures/corpus 中每个项目对照 pins.json；必须输出 CORPUS PASS projects=<n>（退出码 0）
python -m scripts.corpus --pin-changes-since main   # 修改 pins.json 之后：只有每个变化都无需所有者决定时才以 0 退出
python -m scripts.refusal_faults leanc/rules/acsl.py --tests tests/test_acsl_rules.py  # 在临时副本中逐一关闭某个模块的每一条拒绝；列出没有任何指定测试会发现的拒绝（退出码 1）
```

## 示例

脚本会把每个示例复制到临时项目，并用临时的 `LEANC_HOME` 批准。接着通过真正的 CLI 运行 `verify` 与 `run --provider mock --regenerate`，再与 `expected.yaml` 比对结果。同一示例的 `verify` 与 `run` 互相独立，会并行执行，各用自己的 `LEANC_HOME`（`--jobs N`，默认为 CPU 数）；使用 `wp` 关卡的示例最后逐一执行，因为证明器的时间上限可能按实际经过的时间计算。SIGINT 或 SIGTERM 会停止正在运行的子进程及其工具，且不写出结果。输出写到 `experiments/results/`（本地生成，已加入 gitignore）。详见 [docs/experiments.md](experiments.md)。

## 回归语料

`python -m scripts.corpus` 把 `tests/fixtures/corpus/projects/<set>/<project>` 下的每个项目复制到临时目录，用全新的 `LEANC_HOME` 批准（`spec approve --yes`），再运行 `verify --json`。子进程以及检查 leanc 导入位置的探测进程以 `python -P -s`（不加载用户站点目录）运行，删除所有继承的 `PYTHON*` 变量，`PYTHONPATH` 只含仓库，并设 `PYTHONDONTWRITEBYTECODE=1`，因此项目中的文件、调用者的 `PYTHON*` 变量和用户站点目录都不能在子进程中替换 leanc 或标准模块。启动 `python -m scripts.corpus` 的环境的其余部分被视为可信：运行器进程自身的 Python 设置、`PATH`（它决定使用哪个 git 以及 leanc 运行的每个工具）和仓库的本地状态。

运行任何项目之前，它拒绝（退出码 2，并给出项目名）含有 `*.py` 文件、名为 `leanc` 的顶层条目、符号链接、特殊文件或无法经 UTF-8 往返或含不可打印字符的文件或目录名的项目，以及作为符号链接的集合目录、项目目录或 pins 文件。每个 pins 条目除 `class`、`exit_code`、`status` 和 `gates` 外还含 `digest`（项目每个普通文件的路径、所有者执行位和内容的 sha256；64 个小写十六进制字符）；文件与 digest 不符的项目会被报告且不运行。然后它把退出码、状态和每个关卡的结果与 `tests/fixtures/corpus/pins.json` 比较。

digest 不符、超时、崩溃、无法解析或结构错误的输出、没有 pin 的项目和没有项目的 pin 都算差异。它每个差异输出一行，最后输出摘要。退出码：只有无差异的完整运行输出 `CORPUS PASS projects=<n>` 并以 0 退出；有差异时为 1（`CORPUS FAIL ...`，或带差异的 `CORPUS PARTIAL ...`）；用法或环境问题为 2；无差异的 `--only GLOB` 运行（可重复；每个模式都必须匹配某个项目）输出 `CORPUS PARTIAL differences=0 ...` 并以 3 退出。其他选项：`--jobs N`（默认 2；使用 `wp` 关卡的项目最后逐一执行）、`--json`、`--write-pins`（运行每个选中的项目，记录 digest 和观察到的结果，保留每个条目的 class；新条目为 `pinned`；每个变化的条目输出一行 `pin written: <key>: ...`，包括 `digest <old> -> <new>`；若有项目没有结果或观察到的条目违反 pins 规则，则什么也不写并以 1 退出）。

SIGINT 或 SIGTERM 会杀掉每个运行中的子进程及其后代进程（父进程已经退出的进程无法找到，会继续运行），放弃尚未开始的项目，删除工作目录，并以 130 或 143 退出，不输出 `CORPUS` 行。若任一层级出现重复键、状态不是 leanc 状态、退出码不是 leanc 为该状态给出的退出码、关卡不是由两个字符串组成的 `[gate, outcome]`、项目键或关卡字符串含不可打印字符，class `attack` 出现在集合 `atk`、`atk2`、`gaps` 之外、digest 缺失、为 null 或不是 64 个小写十六进制字符，或文件文本与 `dump_pins` 为其写出的文本不完全相同，pins.json 被拒绝（退出码 2）。

在 REV 读取的 pins.json 可以使用任意格式，也可以没有 digest。这些集合的 class 为 `attack`（`gaps` 收录已知关卡缺口的复现项目）；其中的对照项目 `atk/i1x_included_ctrl`、`atk2/d1x_crc32_no_zlib`、`gaps/e8_ctl`、`gaps/e11_inc_harness` 以及其他所有集合的 class 为 `pinned`。`--pin-changes-since REV` 把工作树中的 `tests/fixtures/corpus/pins.json` 与 REV 中同一路径比较（git 以 `git --no-replace-objects -C <仓库>` 运行，不带任何 `GIT_*` 变量）；REV 必须是提交、是 HEAD 的祖先且不是 HEAD，否则退出码为 2。若 REV 中没有 pins 文件，它输出 `needs owner decision: no pins file at REV: the corpus is new` 并以 1 退出。

无需所有者决定的变化：新增项目，以及 `attack` 条目在 digest 和 class 不变时由成功状态变为 COMPILE_ERROR、STATIC_ANALYSIS_WARNING、RUNTIME_TEST_FAILED、COUNTEREXAMPLE_FOUND、UNKNOWN 或 TOOL_ERROR。其他任何变化（删除、class 或 digest 变化、`pinned` 条目的任何变化、其他状态变化）都输出 `needs owner decision` 并以 1 退出。

## 合并闸门

`python -m scripts.merge_gate` 在即将被合并的那个 HEAD 上强制执行“修复 → 测试 → 合并”。它按以下顺序执行，第一个失败就停止，没有跳过选项：

1. 用明确的 refspec 获取基准分支。要求所有改动都已提交、HEAD 与基准不同，且 HEAD 包含基准分支。
2. 把固定下来的 HEAD 检出到一个全新的临时 worktree。之后每一步都在其中执行，并去除所有 `PYTEST_*`/`PYTHON*` 环境变量；闸门会确认 `leanc` 是从这个 worktree 导入的。
3. 运行 `python -m scripts.constraints`。
4. 用 `python -m scripts.sharded_suite` 运行完整测试：先并行运行各组测试文件，再单独运行使用 Frama-C 的测试，期间没有其他测试同时运行。实际运行的测试必须与一次普通的 `pytest --collect-only` 列出的完全一致；合并后的 junit 报告必须显示测试数大于 0，且没有失败、错误或跳过；出现跳过代表缺少必要的工具。测试进程崩溃、被杀掉或没有写出报告，这一步就失败。
5. 运行 `python -m scripts.run_experiments`，必须报告 N/N 且 N > 0。
6. 检查批准兼容性：对每个自基准分支以来未改动的示例目录，用基准代码做出的批准，在 HEAD 代码下必须仍然有效。至少要有一个示例目录未改动，否则这一步失败。
7. 确认 worktree 仍在固定的 HEAD 上且没有被改动。

SIGINT 或 SIGTERM 会停止正在运行的步骤及其工具（例外情况与回归语料运行器相同），并删除 worktree。

成功时输出 `MERGE GATE PASS head=<sha> base=<sha>`。合并之前要先获取远端，确认远端基准分支仍等于输出中的 base sha（否则重新运行闸门），然后只合并输出中的 head sha（使用 `expectedHeadSha` 和 merge commit）。之后有任何新 commit，都必须重新运行闸门。

## 完整测试套件需要的工具

完整测试需要 clang-18、gcc、CBMC 5.95.1 及其 `goto-cc` 与 `goto-instrument`（使用真实工具的 inductive 测试会运行它们；缺少 goto 工具或使用其他版本会让这些测试失败，绝不跳过）、bwrap、位于 /usr/ 的 llvm-symbolizer 和与 clang 的 LLVM 主版本相同的 llvm-dwarfdump（都在 llvm-18 软件包中），以及支持 AVX2 的 x86-64 CPU（SIMD 测试会执行 AVX2 代码）。WP 测试以及 `wp` 规格的完整性测试需要支持 `-print-machdep-builtin-macros` 的 Frama-C >= 33（已用 33.0 测试）及其 `e-acsl-gcc` 与 `ocamlfind`，以及 Alt-Ergo、Z3 与 CVC5（已安装 Frama-C 而缺少某个 prover 或 `e-acsl-gcc` 时，用到它的测试会失败，不会跳过）；第二个 SAT 求解器的测试需要随 Lean 提供的 `cadical`；Lean 测试需要带有 `leanchecker`、`leanexport` 与 `con-ron` 的 Lean 4 toolchain（已用 4.35.0 测试；已安装 Lean 而缺少其中之一时，用到它的测试会失败）。

`tests/test_glibc_names.py` 需要 glibc 2.39 及其 libc6-dev 头文件、它们包含的 linux-libc-dev 头文件、`nm` 以及共享库 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2`（`leanc/rules/glibc_names.py` 固定的版本）；在其他 glibc 上它会失败，不会跳过。缺少某个工具时相关测试会被跳过，因此合并闸门需要全部工具。
