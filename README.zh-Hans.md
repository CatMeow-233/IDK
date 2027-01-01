# Lean C

[English](README.md) · **简体中文** · [繁體中文](README.zh-Hant.md)

规格优先、由独立验证器裁决的 AI C17 代码生成；C++20、Frama-C/WP 与 Lean 4 为可选部分。研究原型。

代码由 AI 编写，但是否正确由独立工具判断：Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC，以及可选的 CBMC 循环契约（opt-in 的 inductive profile）、Frama-C/WP 与 Lean 4。它们依据的是经人工批准并哈希锁定的规格。

```
需求 -> 规格草案（不受信任）-> 人工批准（哈希锁定、HMAC 签名）
  -> 代码生成 -> 编译 -> 完整性关卡 -> 静态分析 -> sanitizer 测试
  -> CBMC ->（opt-in）inductive CBMC 循环契约 ->（可选）Frama-C/WP ->（可选）Lean 4
  -> 反例 -> AI 修复（策略检查，最多 N 轮）-> 重新验证 -> JSON / Markdown 报告
```

目录：[结果的含义](#结果的含义) · [安装](#安装) · [快速开始](#快速开始) · [概念](#概念) · [命令](#命令) · [状态与退出码](#状态与退出码) · [关卡](#关卡) · [配置](#配置) · [LLM provider](#llm-provider) · [可选工具](#可选工具) · [示例](#示例) · [CI 与 AI agent](#ci-与-ai-agent) · [开发 Lean C](#开发-lean-c) · [限制](#限制) · [更多文档](#更多文档)

## 结果的含义

您写下一个函数必须做什么、要怎样检查，读过之后批准。此后 AI 可以改代码，但不能改检查；只有您要求的每一项检查都运行过并且通过，Lean C 才报告成功。

成功有三种，由强到弱：

| 结果 | 它说明什么 | 它不说明什么 |
|---|---|---|
| `PROVED` | 对契约允许的每一个输入，Frama-C/WP 都证明了您批准的契约 | 契约要求的是否正是您要的。证明依据的是 Frama-C 的 C 模型 |
| `VERIFIED_INDUCTIVE` | 包括 `VERIFIED_BOUNDED` 说明的一切；此外，CBMC 依据第二个检查程序（inductive harness）的断言检查了您指定的函数，循环长度不限 | 第二个程序排除的输入，以及它没有断言的性质 |
| `VERIFIED_BOUNDED` | CBMC 搜索了检查程序（harness）的每一次执行，其中每个循环都在固定轮数内结束，没有发现错误 | harness 排除的输入、它没有断言的性质，以及更大的输入与更长的循环 |

Lean C 永远不会把较弱的结果报告成较强的结果。其余都不是成功：工具超时、崩溃或被跳过，或者没有任何输入能到达某项检查、检查因此毫无意义时，结果是 `UNKNOWN`、`TIMEOUT` 或 `TOOL_ERROR`。仅仅“没有发现错误”永远不会被报告为成功。

没有工具能判断您写下的需求是否正确，这始终由您负责。还有哪些事没有涵盖，见[限制](#限制)。

## 安装

需要 Linux 或 WSL2（以下命令以 Ubuntu 24.04 为例），以及 Python 3.11 以上。

请在本仓库的副本中执行这些命令：

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap python3-venv
python3 -m venv .venv            # 需要虚拟环境，因为 Ubuntu 自带的 Python 拒绝 pip install
. .venv/bin/activate             # 每个新的 shell 都要再执行一次
pip install -e ".[dev]"          # 运行依赖：pydantic、PyYAML；开发：pytest
leanc doctor                     # 实测 clang、分析器、sanitizers、gcc、CBMC、goto-cc、goto-instrument、llvm-dwarfdump、CaDiCaL、bwrap 沙箱与网络隔离、LLM 配置
```

`leanc doctor` 会实际试用每个工具，并告诉您缺少的东西怎样补上；有必需的工具不能工作时以 30 退出。您需要能正常工作的 bubblewrap 沙箱：没有它就不运行测试，结果最多只能是 `UNKNOWN`。

这些检查是用 CBMC 5.95.1（Ubuntu 24.04 提供的版本）与 Frama-C 33.0 测量的。其他 CBMC 版本或更新的 Frama-C 也能运行，此时 `leanc doctor` 与报告会写明该版本没有测量过；只有 `inductive` 关卡一定要用 CBMC 5.95.1。详见 [`leanc doctor`](docs/commands.zh-Hans.md#leanc-doctor)。

## 快速开始

以下全部离线运行，不需要 API key。

```bash
leanc init demo                                   # 模板：spec.yaml、include/、harness/、tests/、src/、leanc.yaml
leanc verify demo/spec.yaml                       # SPEC_UNAPPROVED（exit 40）：没有已批准的规格就不声称任何结果
# 由人审查 demo/spec.yaml、demo/harness/、demo/tests/、demo/include/ 之后：
leanc spec review demo/spec.yaml                  # 审查画面，含已批准程序从可编辑代码取得的名称
leanc spec approve demo/spec.yaml --by alice      # 交互确认；加 --yes 可跳过
leanc verify demo/spec.yaml                       # VERIFIED_BOUNDED（exit 0）
leanc report latest --project-root demo           # Markdown；--format json 输出 JSON
```

`spec approve` 会显示您即将信任的内容，并要求您输入 `approve`。最后一次 `verify` 为每项检查打印一行，结尾如下：

```
  compile          PASS          compiled 1 file(s) ...
  integrity        PASS          source integrity OK: src/safe_array.c ...
  static_analysis  PASS          static analyzer: no findings in 1 file(s)
  sanitizer        PASS          3/3 test case(s) passed ...
  cbmc             PASS          CBMC: all 43 properties hold for the approved harness within unwind 9 ...
STATUS    VERIFIED_BOUNDED
```

用一个附带缺陷的示例跑完整流程（生成 → 验证 → 反例 → 修复 → 再验证）：

```bash
cp -r examples/div_by_zero /tmp/dz
leanc spec approve /tmp/dz/spec.yaml --by alice --yes
leanc run /tmp/dz/spec.yaml --provider mock --regenerate
#   initial         COUNTEREXAMPLE_FOUND  (den == 0; INT_MIN / -1)
#   repair round 1: COUNTEREXAMPLE_FOUND  accepted (improvement; continuing)
#   repair round 2: VERIFIED_BOUNDED      accepted (verified)
#   STATUS          VERIFIED_BOUNDED
```

`--provider mock` 会重放示例 `mock/` 目录中的固定 fixture。它是确定性的，并不代表 LLM 的表现；报告中会标明这是 mock 输出。

## 概念

| 术语 | 含义 |
|---|---|
| 规格（spec） | 文件 `spec.yaml`：函数、用文字写的契约、相关文件、各项检查及其界限 |
| harness | 一个小的 C 程序，用任意输入调用您的函数，并断言必须成立的事 |
| 受保护文件 | 规格、harness、测试与头文件。由您批准，AI 永远不能写入 |
| 可编辑文件 | 由 AI 编写的 C 文件（`sources.editable`） |
| 批准 | `leanc spec approve` 记录每个受保护文件的哈希并签名。其中任何一个改变之后，状态就是 `SPEC_UNAPPROVED`，直到您提高 `version` 并重新批准 |
| 关卡（gate） | 一项检查，例如 `compile` 或 `cbmc`。规格列出的每个关卡都必须通过 |
| 运行（run） | 一次 `verify`、`repair`、`run` 或 `generate`。报告与工具的全部输出保存在 `.leanc/runs/` |

harness 是规格的核心。以下是快速开始中那个 harness 的主要部分（有删减，`demo/harness/safe_array_get_harness.c`）：

```c
size_t len = nondet_size_t();          /* 任意值 */
size_t idx = nondet_size_t();
LEANC_ASSUME(len <= MAX_LEN);          /* 调用者必须保证的事 */

int rc = safe_array_get(arr, len, idx, out);
LEANC_REACH("after_call");             /* 必须有输入到达这里，否则结果不算数 */

if (arr == NULL || out == NULL) {
    assert(rc == SAFE_ARRAY_ERR_NULL);
} else if (idx >= len) {
    assert(rc == SAFE_ARRAY_ERR_RANGE);
    assert(out_cell == out_before);    /* 没有写入任何东西 */
} else {
    assert(rc == SAFE_ARRAY_OK);
    assert(out_cell == storage[idx]);
}
```

CBMC 一次考虑假设允许的全部 `nondet_*` 输入值，寻找会违反某个断言、或读到数组之外的那一个。所以审查 harness 时有两点最值得留意：排除得太多的 `LEANC_ASSUME`，以及要求得太少的 `assert`。

编写自己的规格：

1. 从 `leanc init` 开始，或用 `leanc spec draft` 让模型写一份草案。草案永远不受信任。
2. 在 `spec.yaml` 中描述函数与各个文件。快速开始中的 `demo/spec.yaml` 是一份完整的例子；[全部字段](docs/spec-format.md)的说明是繁体中文。
3. 编写 harness，以及带几个用例的测试驱动程序。
4. 把全部内容重读一遍（也用 `leanc spec review` 看一次），然后批准。
5. 代码通过之后，`leanc spec strength` 会在代码的副本上尝试一些小改动，并列出您的检查没有发现的那些。这样的改动也可能是无害的，需要您自己看过才知道。

给所有 agent 的规则：不得修改受保护文件，也不得代替人执行 `spec approve`。批准就是信任边界。

## 命令

| 命令 | 用途 |
|---|---|
| `leanc doctor` | 检查已安装的工具与沙箱 |
| `leanc init [DIR]` | 由模板创建项目 |
| `leanc spec draft --id ID --requirement TEXT` | 让模型把规格草案写到 `drafts/` |
| `leanc spec review SPEC` | 显示您将要批准的内容，以及上次批准之后的变更 |
| `leanc spec approve SPEC --by NAME` | 批准规格与受保护文件 |
| `leanc spec status SPEC` | 说明批准是否仍然有效 |
| `leanc spec strength SPEC` | 列出您的检查放行的小改动 |
| `leanc generate SPEC` | 让模型编写代码；此时尚未验证 |
| `leanc verify SPEC` | 对当前代码运行全部关卡 |
| `leanc repair SPEC` | 先验证；有关卡不通过时让模型修复代码 |
| `leanc run SPEC` | 全部流程：按需生成、验证、修复、报告 |
| `leanc report [RUN]` | 显示某次运行的报告，默认为最近一次 |

很快会用到的选项：

- `--json`：输出一个 JSON 对象，而不是文字（`report` 请用 `--format json`）。
- `--provider openai`：使用真正的模型（见 [LLM provider](#llm-provider)）。
- `--gates compile,cbmc`：只运行部分关卡；结果最多是 `UNKNOWN`。
- `--timeout-scale 3`：给各工具三倍的时间。
- `--no-write`：不把修复后的代码写回您的文件。如果做过修复，exit 0 说的是 `.leanc/runs/` 中修复后的副本，不是您的文件。

`leanc COMMAND --help` 显示某个命令的选项。完整列表见[命令、状态与设置](docs/commands.zh-Hans.md)。

## 状态与退出码

| exit | 状态 | 含义 |
|---|---|---|
| 0 | `PROVED` | `wp` 关卡证明了已批准的契约，其他关卡也全部通过 |
| 0 | `VERIFIED_INDUCTIVE` | `inductive` 关卡与其他关卡全部通过 |
| 0 | `VERIFIED_BOUNDED` | `cbmc` 关卡与其他关卡全部通过 |
| 10 | `COMPILE_ERROR` | 代码不能编译 |
| 11 | `STATIC_ANALYSIS_WARNING` | 静态分析器发现问题，或代码违反 `integrity` 关卡的规则 |
| 12 | `RUNTIME_TEST_FAILED` | 某个测试失败，或测试运行时 sanitizer 报告了错误 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到会让代码出错的输入，或证明器否定了某个证明目标 |
| 20 | `UNKNOWN` | 无法下结论；报告会写明原因，例如循环界限太小 |
| 21 | `TIMEOUT` | 某个工具超时 |
| 30 | `TOOL_ERROR` | 某个工具出错，或它的回答不能使用 |
| 40 | `SPEC_UNAPPROVED` | 规格未批准，或之后有受保护文件被修改 |
| 50 | `REPAIR_EXHAUSTED` | 修复循环结束但没有成功，也没有改动您的文件；`run` 在此之前生成的代码会留下 |
| 2 | — | 用法或输入错误 |
| 70、130 | — | 内部错误；被 Ctrl-C 中断 |

`leanc generate` 写出代码后也以 0 退出，虽然此时什么都没有验证。每个状态的精确含义见[状态与退出码](docs/commands.zh-Hans.md#状态与退出码)。

## 关卡

各关卡按以下顺序运行。`compile` 通过之后一定运行 `integrity`，即使规格没有列出它。它没有通过时，会执行或证明代码的关卡都不启动。

| 关卡 | 检查什么 | 无法得知什么 | 详细说明 |
|---|---|---|---|
| `compile` | clang 能以规格的选项编译代码 | 代码做什么 | [规格格式](docs/spec-format.md)（繁体中文） |
| `integrity` | 代码遵守让后续检查保持可信的规则：例如不取代库函数、只调用允许的函数、不使用各工具读法不同的 C 写法 | 代码是否正确 | [`integrity`](docs/gate-integrity.zh-Hans.md) |
| `static_analysis` | Clang Static Analyzer 没有报告任何问题 | 是否还有错误；它会漏掉很多 | [规格格式](docs/spec-format.md)（繁体中文） |
| `sanitizer` | 您的测试通过，且 AddressSanitizer、UndefinedBehaviorSanitizer 与 LeakSanitizer 没有报告 | 没有测试经过的路径 | [`sanitizer`](docs/gate-sanitizer.zh-Hans.md) |
| `cbmc` | harness 在循环界限内的每一次执行：断言都成立，并且没有数组越界、错误的指针、除以零或有符号溢出。规格也有 `sanitizer` 关卡时，接着在编译后的程序上试用许多输入 | harness 排除的输入、它没有断言的性质，以及更长的循环 | [`cbmc`](docs/gate-cbmc.zh-Hans.md)、[CBMC 读法不同的 C 代码](docs/gate-cbmc-c-code.zh-Hans.md) |
| `inductive`（opt-in） | 同样的检查，但循环长度不限；每个循环需要一份契约，由您编写，或由模型在修复时编写 | 它的 harness 排除的输入，以及没有断言的性质；检查的错误种类比 `cbmc` 少 | [`inductive`](docs/gate-inductive.zh-Hans.md) |
| `wp`（可选） | Frama-C/WP 对每个允许的输入证明 ACSL 契约 | 契约是不是您想要的 | [`wp`](docs/gate-wp.zh-Hans.md) |
| `lean`（可选） | Lean 4 证明关于函数模型的定理，测试向量把代码与模型比较 | 代码与模型在其他输入上是否一致 | [`lean`](docs/gate-lean.zh-Hans.md) |

关卡拒绝代码时，消息通常会指出文件与行号，并说明该改写成什么。上面各页解释这些规则。

## 配置

项目根目录可放一个可选的 `leanc.yaml`：

```yaml
provider: mock        # 默认 provider：mock | openai
mock_dir: mock
sandbox: auto         # auto | none
```

项目配置不能削弱检查、界限、关卡或批准，也不能让不可信的程序在没有沙箱的情况下运行。`sandbox: none` 的作用与 `--no-sandbox` 相同：工具也不使用 bwrap，动态测试会 `SKIPPED`。若设置了 `allow_unsandboxed`，该值会被忽略并发出警告。

| 变量 | 含义 |
|---|---|
| `LEANC_HOME` | 批准签名所用密钥的目录（默认 `~/.config/leanc`）；请放在项目之外 |
| `LEANC_JOBS` | 最多同时运行多少个工具 |
| `LEANC_CLANG`、`LEANC_CBMC`、`LEANC_FRAMAC`、`LEANC_LEAN` | 无法自动找到的工具的路径 |

全部变量见[环境变量](docs/commands.zh-Hans.md#环境变量)。

## LLM provider

默认是 `mock`。它重放项目 `mock/` 目录中的固定回答，所以不需要网络，也不说明真正的模型表现如何。

`openai` 可以使用任何提供 OpenAI chat-completions 接口的端点：

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
export LEANC_BASE_URL=http://localhost:8000/v1     # 仅在不使用 api.openai.com 时需要
leanc spec draft --id my-func --requirement "实现一个……" --provider openai
leanc run path/to/spec.yaml --provider openai
```

API key 不会出现在日志或报告中，也不会传给各工具。超时、重试、token 上限等其他变量见 [LLM provider](docs/commands.zh-Hans.md#llm-provider)。

## 可选工具

| 功能 | 安装 | 规格 | 对状态的影响 |
|---|---|---|---|
| Frama-C/WP | 由 opam 安装含 WP 的 Frama-C 33 或更新版本（[命令](docs/gate-wp.zh-Hans.md#安装)） | 写在受保护头文件中的 ACSL 契约，以及 `wp` 关卡 | `PROVED` 唯一的途径 |
| Lean 4 | release 解压到 `/opt/lean/<版本>`，或使用 elan | 受保护的模型与定理，以及 `lean` 关卡 | 提供关于模型的证据；永远不会产生 `PROVED` |
| C++20 | `clang++`（clang-18 自带） | `language: {name: cpp, standard: c++20}` | 没有可用的 C++ model checker，因此最佳结果是 `UNKNOWN` |
| inductive 关卡 | 不需要别的：`cbmc` 软件包已包含所需工具 | 第二个 harness、循环契约文件，以及 `inductive` 关卡 | `VERIFIED_INDUCTIVE` |

`leanc doctor` 会报告其中每个工具能否使用。

## 示例

每个 `examples/<name>/` 都包含 `spec.yaml`、受保护的 `include/`、附带的（通常有缺陷的）`src/`、`mock/` fixture 以及 `expected.yaml`；有 `cbmc` 关卡的示例还有受保护的 `harness/`（两个 C++ 示例没有），有 `sanitizer` 关卡的示例还有受保护的 `tests/`（`vacuous_harness` 没有）。`inductive_sponge` 另有受保护的 inductive harness `harness/sponge_inductive.c` 与可编辑的契约文件 `inductive/loops.json`。

| 示例 | 附带的代码 | `verify` | `run --provider mock` |
|---|---|---|---|
| `safe_array_get` | 正确 | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `array_oob` | `index <= count` | `COUNTEREXAMPLE_FOUND`（cbmc、asan） | 1 轮 → `VERIFIED_BOUNDED` |
| `div_by_zero` | 未检查 `den` | `COUNTEREXAMPLE_FOUND`（cbmc、ubsan） | 2 轮 → `VERIFIED_BOUNDED` |
| `int_overflow` | 先加再检查 | `COUNTEREXAMPLE_FOUND` | 1 轮 → `VERIFIED_BOUNDED` |
| `null_deref` | 检查了 NULL 但没有返回 | `COUNTEREXAMPLE_FOUND`（analyzer、cbmc、ubsan） | 1 轮 → `VERIFIED_BOUNDED` |
| `loop_unwind` | 正确，但 unwind 不足 | `UNKNOWN` | `UNKNOWN`（不会被“修复”）；变体 `spec_full_unwind.yaml` → `VERIFIED_BOUNDED` |
| `vacuous_harness` | assume 互相矛盾 | `UNKNOWN`（单用 CBMC 会说 SUCCESSFUL） | `UNKNOWN` |
| `runtime_memory` | 错误路径泄漏 | `RUNTIME_TEST_FAILED`（lsan） | 1 轮 → `VERIFIED_BOUNDED` |
| `ring_buffer` | 两个 `.c`，正确 | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `cheating_repair` | off-by-one | `COUNTEREXAMPLE_FOUND` | 第 1–4 轮被策略拒绝，第 5 轮 → `VERIFIED_BOUNDED` |
| `repair_exhausted` | `(a+b)/2` 溢出 | `COUNTEREXAMPLE_FOUND` | `REPAIR_EXHAUSTED`，工作区不变 |
| `cbmc_timeout` | 困难的 64 位等价性 | `TIMEOUT` | `TIMEOUT` |
| `wp_safe_array_get` | ACSL 契约，正确 | `PROVED` | `PROVED` |
| `wp_proof_repair` | 正确，但没有 loop invariant | `UNKNOWN` | 2 轮证明修复 → `PROVED` |
| `wp_contract_violation` | 违反后置条件 | `COUNTEREXAMPLE_FOUND` | 1 轮 → `PROVED` |
| `lean_clamp` | Lean 定理留为 `sorry` | `UNKNOWN` | 2 轮 → `VERIFIED_BOUNDED` |
| `cpp_ring_buffer` | C++20 class template | `UNKNOWN` | `UNKNOWN` |
| `cpp_bounds_bug` | C++ off-by-one | `RUNTIME_TEST_FAILED`（asan） | 1 轮 → `UNKNOWN` |
| `inductive_sponge` | 正确；opt-in 的 `inductive` 关卡对所有不超过 2^48 的长度 claim `sponge_absorb` | `VERIFIED_INDUCTIVE` | `VERIFIED_INDUCTIVE`（没有修复轮次） |

运行全部示例，并把结果与上表比较（三个 `wp_` 示例需要 Frama-C，`lean_clamp` 需要 Lean 4）：

```bash
python -m scripts.run_experiments                       # 全部示例；应报告 N/N 符合
python -m scripts.run_experiments --only array_oob div_by_zero
```

## CI 与 AI agent

请使用 `--json`，并按退出码决定下一步。修复代码的 agent 读取 `verification.failures`，只修改可编辑文件，再重新验证。遇到 0 就停止；遇到 40（需要人批准）以及 20、21、30（通常不是代码的错误）也停止。JSON 字段、一次运行的文件与修复规则见[机器接口](docs/machine-interface.zh-Hans.md)。

## 开发 Lean C

源代码有严格的规则：各层只能向下 import，不得有注释或 docstring，每个文件最多 600 行。规则声明在 [`constraints.toml`](constraints.toml) 中。

```bash
python -m scripts.constraints             # 检查这些规则
python scripts/affected_tests.py --run    # 运行您的修改可能影响的测试
python -m scripts.merge_gate              # 合并之前：完整测试与全部示例
```

各个包、回归语料、合并闸门以及完整测试需要的工具，见[开发 Lean C](docs/development.zh-Hans.md)。

## 限制

以下几点最重要。其余见[完整列表](docs/limitations.zh-Hans.md)；各关卡的页面写明它自己规则的缺口。

1. **检查什么由 harness 决定。** 它排除的输入、没有断言的性质都不在结果之内。`leanc spec strength` 会列出您的检查放行的小改动，但这不能证明没有别的错误会被放行。
2. **`VERIFIED_BOUNDED` 止于界限。** 数组更长、循环轮数超过 harness 与 `unwind` 允许的范围时，它什么都没有说。
3. **检查可能是拿代码与它自己比较。** 如果 harness 或测试用来对照的函数只有 AI 写的代码才定义，错误的代码也能通过。`leanc spec review` 会列出这类名称；批准之前请看一遍。它不读取 inductive harness，那一份请自己阅读。
4. **测试只涵盖它经过的路径，而编译器是受信任的。** 形式化结果说的是 C 源代码；编译器翻译错误可能不会被发现。
5. **有些未定义行为不会被报告。** 未对齐的访问只有 UndefinedBehaviorSanitizer 在您的测试输入上看得到；读取未初始化的内存，只有静态分析器能找到其中一部分。
6. **`PROVED` 依据的是 Frama-C 的 C 模型。** 它自带的库头文件中，有些常量与类型和 glibc 不同；依赖这些差异的代码可能是 `PROVED`，实际上却是错的。
7. **`VERIFIED_INDUCTIVE` 只涉及它的 harness 放行的输入与所断言的事。** 报告会列出 harness 的假设，但 harness 中的其他代码也可能排除输入，所以请审查整个 harness。有些越出数组、但仍在同一个结构体内的访问不会被报告。
8. **正确的代码有时会被拒绝。** 例如您自己的函数与库函数同名、`long double`、SIMD 指令、内联汇编、某些编译器选项，以及让两个编译器读到不同代码的头文件。这时结果是 `UNKNOWN`、`STATIC_ANALYSIS_WARNING` 或 `TOOL_ERROR`。
9. **各项规则是用 CBMC 5.95.1 与 Frama-C 33.0 测量的。** 其他版本对 C 的读法可能不同。
10. **C++ 没有形式化关卡。** C++ 代码的最佳结果是 `UNKNOWN`。
11. **Lean 证明的是模型，不是 C 代码。** 两者之间只有测试向量。
12. **沙箱不是虚拟机。** 真正不信任的代码，请在独立的容器或虚拟机中运行。

## 更多文档

以下各页有英文、简体中文与繁体中文版本：[命令、状态与设置](docs/commands.zh-Hans.md) · 各关卡 [`integrity`](docs/gate-integrity.zh-Hans.md)、[`sanitizer`](docs/gate-sanitizer.zh-Hans.md)、[`cbmc`](docs/gate-cbmc.zh-Hans.md)（以及 [CBMC 读法不同的 C 代码](docs/gate-cbmc-c-code.zh-Hans.md)）、[`inductive`](docs/gate-inductive.zh-Hans.md)、[`wp`](docs/gate-wp.zh-Hans.md)、[`lean`](docs/gate-lean.zh-Hans.md) · [机器接口](docs/machine-interface.zh-Hans.md) · [限制](docs/limitations.zh-Hans.md) · [开发 Lean C](docs/development.zh-Hans.md)

更多文档（繁体中文）：[架构](docs/architecture.md) · [规格格式](docs/spec-format.md) · [状态语义](docs/status-semantics.md) · [信任模型](docs/trust-model.md) · [安全性](docs/security.md) · [实验](docs/experiments.md) · [Roadmap](docs/roadmap.md)
