# Lean C

[English](README.md) · **简体中文** · [繁體中文](README.zh-Hant.md)

规格优先、由独立验证器裁决的 AI C17 代码生成（V2 另支持 C++20、Frama-C/WP、Lean 4）。研究原型。

代码由 AI 编写，但是否正确由独立工具判断：Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC，以及可选的 CBMC 循环契约（opt-in 的 inductive profile）、Frama-C/WP 与 Lean 4。它们依据的是经人工批准并哈希锁定的规格。

```
需求 -> 规格草案（不受信任）-> 人工批准（哈希锁定、HMAC 签名）
  -> 代码生成 -> 编译 -> 完整性关卡 -> 静态分析 -> sanitizer 测试
  -> CBMC ->（opt-in）inductive CBMC 循环契约 ->（V2）Frama-C/WP ->（V2，可选）Lean 4
  -> 反例 -> AI 修复（策略检查，最多 N 轮）-> 重新验证 -> JSON / Markdown 报告
```

目录：[安装](#安装) · [快速开始](#快速开始) · [概念](#概念) · [命令](#命令) · [状态与退出码](#状态与退出码) · [关卡规则](#关卡规则) · [机器接口（AI agent / CI）](#机器接口ai-agent--ci) · [LLM provider](#llm-provider) · [配置](#配置) · [V2 工具](#v2-可选工具) · [示例](#示例) · [开发 Lean C](#开发-lean-c) · [限制](#限制)

---

## 安装

需要 Linux 或 WSL2（以下命令以 Ubuntu 24.04 为例），以及 Python 3.11 以上。

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap
pip install -e ".[dev]"          # 运行依赖：pydantic、PyYAML；开发：pytest
leanc doctor                     # 实测 clang、分析器、sanitizers、gcc、CBMC、goto-cc、goto-instrument、llvm-dwarfdump、bwrap 沙箱与网络隔离、LLM 配置
```

`leanc doctor` 会实际运行每个工具，并为每项失败的检查给出修复方法；有必需的检查失败时以 exit 30 结束。加上 `--json` 可获得机器可读输出（`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`）。如果 bubblewrap 沙箱不可用，sanitizer 测试会被跳过，整体状态最多只能是 `UNKNOWN`（见 [安全性](docs/security.md)）。

Ubuntu 24.04 的 `cbmc` 软件包是 CBMC 5.95.1，并同时安装 `goto-cc` 与 `goto-instrument`；只有 opt-in 的 `inductive` 关卡用到它们。doctor 中的 `goto-cc (inductive gate)`、`goto-instrument (inductive gate)` 与 `cbmc release pin (inductive gate)` 三行不是必需检查，因此永远不会造成 exit 30：它们报告这两个工具是否找得到，以及 `cbmc`、`goto-cc`、`goto-instrument` 是否都输出经过测试的版本标记 `(cbmc-5.95.1)`。否则 `inductive` 关卡为 `ERROR`。有界的 `cbmc` 关卡与 `wp` 关卡只在 CBMC 5.95.1 与 Frama-C 33.0 上测量过：换用其他版本时它们照常运行，也可以通过，但 `leanc doctor` 与报告的假设会写明这一点。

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
| 项目根目录 | 最近一个含 `leanc.yaml` 的上级目录，否则为规格文件所在目录；可用 `--project-root` 覆盖。`spec draft` 没有规格文件，未给出 `--project-root` 时使用当前目录 |
| 规格（`spec.yaml`） | 可信契约：目标签名、契约、源文件、编译/分析/测试/CBMC 设置、必需 `gates`。格式见 [docs/spec-format.md](docs/spec-format.md) |
| 受保护文件 | 规格、`sources.headers`、`verification.harness`、`tests.driver`、`inductive.harness`，以及 V2 的 ACSL 头文件、Lean spec/vectors。生成与修复永远不会写入这些文件 |
| 可编辑文件 | `sources.editable`，规格有相应段落时另有 `lean.proofs` 与 `inductive.contracts`：修复唯一能写入的文件（`generate` 只写 `sources.editable`）。它们不计入批准的哈希 |
| 批准 | `leanc spec approve` 把规格的语义哈希与每个受保护文件的 SHA-256 绑定进一条记录，并用 `LEANC_HOME`（默认 `$XDG_CONFIG_HOME/leanc`，未设置 `XDG_CONFIG_HOME` 时为 `~/.config/leanc`）中的密钥签名。任何改动都会导致 `SPEC_UNAPPROVED`，直到重新批准为止，而且 `version` 必须递增。回滚账本会拒绝已被取代的批准 |
| 规格草案 | `leanc spec draft` 写入 `drafts/<id>/`，并标记为 `provenance: ai-draft`。在人工审查并批准之前，它永远不受信任 |
| 关卡（gate） | 一个验证阶段：`compile`、`integrity`（强制；在编译关卡通过后运行）、`static_analysis`、`sanitizer`、`cbmc`、opt-in 的 `inductive`，V2 另有 `wp`、`lean`。必须每个必需关卡都运行且通过，才算成功 |
| 运行（run） | 每次 `generate` / `verify` / `repair` / `run` 都会创建 `.leanc/runs/<run_id>/`。`spec draft` 会创建 `.leanc/runs/draft-<UTC 时间戳>-<hex>/`，用来存放它的 `leanc.log` 以及真实 provider 的 `llm/` transcript；除非命令中止（见 exit 2），其中不会写入 `run.json`，所以 `report latest` 会跳过它。`spec strength` 同样只创建 `.leanc/runs/strength-<UTC 时间戳>-<hex>/`，内含 `leanc.log` 和 `strength.json` |

给所有 agent 的规则：不得修改受保护文件，也不得代替人执行 `spec approve`。批准就是信任边界。

已批准程序从可编辑代码取得的名称。交互式 `spec approve` 的审查画面和 `leanc spec review SPEC` 按链接层名称（不含宏、类型和文件内局部名称）列出函数与对象，按程序分三类行：已批准程序使用、链接进该程序的已批准文件都没有定义、且不是函数库名称的名称，在该程序中只有可编辑代码（AI 编写的部分）能定义它们（另一个已批准程序可能自己定义同一名称）；原生驱动程序只以非强定义形式定义的名称（`nm` 类型不是强定义 `T`、`D`、`B`、`R`，不是局部字母，也不是未定义的 `U`、`w`、`v`：弱定义 `W`/`V`、common `C`、unique `u`、间接 `i`、绝对 `A`、未知字母），链接时可编辑代码中的定义会取代驱动程序自己的定义或与之冲突（完整性关卡拒绝这样的可编辑定义）；以及 harness 在 harness 文件以外的文件（通常是受保护头文件）中定义的名称，可编辑代码也能编译同一定义，CBMC 对两者只保留一个函数体（只有当该定义在两者中含义相同时，cbmc 关卡才会通过）。目标函数总是第一行。已批准程序从这些名称得到的，就是或可能是可编辑代码定义的内容：如果 harness 检查 `crc_two(b) == crc32(0, b, 2)`，而 `crc32` 只在受保护头文件中声明，那么它可能比较的是可编辑代码与可编辑代码，结果仍可能是 `VERIFIED_BOUNDED`。（测试驱动程序与它自己的 `__attribute__((weak))` `crc32` 比较时不会如此：完整性关卡拒绝可编辑代码中的那个定义，见下方“驱动程序的定义”。）这个列表只用于显示：它从不阻止批准，也不改变批准记录、账本、`spec approve` 的 JSON 或任何验证结果。列表完整只表示每个指定的程序都已按这些规则读取，不表示可编辑代码没有其他途径进入已批准程序（见“限制”）。它在一个临时副本（`/tmp/leanc-review-*`，结束后删除）中计算；副本中有受保护文件，并在每个可编辑路径（`sources.editable`、`lean.proofs` 和 `inductive.contracts`）放一个占位文件，其第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。Lean C 从不打开可编辑文件，沙箱内的工具只看得到副本、系统目录和工具自身所在的目录，因此只要项目不在这些目录之内，可编辑文件的内容、是否存在、类型和大小既不影响列表，也不影响运行时间。以 `#include` 包含可编辑文件的已批准程序（也包括经由 `__has_include` 或包含搜索顺序）会在占位文件上失败，显示为 `NOT READ`（“includes the editable file ...”）；内联汇编中普通的汇编器 `.include` 也同样失败，但只是尽力而为：已批准程序中的内联汇编仍可能不被发现地读取文件（`.incbin`、汇编器宏）。harness 用 `cbmc --show-symbol-table` 读取（其函数体和初始化式用到、自身没有函数体也没有初始化式的名称，以及位置在 harness 文件之外的外部定义；harness 文件自身中的定义，包括暂定定义如 `int g;`，算作 harness 自己的定义，可编辑代码在另一位置定义该名称时 cbmc 关卡以 `ERROR` 停止），每个原生驱动程序用 `clang -c`（sanitizer 构建的选项）和 `nm` 读取。不论 `spec.gates` 如何，inductive harness 以外的每个指定程序都会被读取；`spec.gates` 中没有关卡使用的程序为 `NOT READ` 时，原因会说明这一点。inductive harness（`inductive.harness`）从不被读取：它永远是一行 `NOT READ`（工具栏为“not read by any tool”），所以有 `inductive` 段的 C spec 的列表永远不完整，`spec review` 对它 exit 30（C++ spec 不计算列表，退出码为 0）；`inductive.harness` 与 `verification.harness` 是同一个文件时，该文件只作为有界 harness 读取一次，inductive 那一行仍是 `NOT READ`，而只有 inductive harness 从可编辑代码取得的名称不会列出；批准者必须阅读该 harness 的文本。当可编辑代码可以定义某个名称（不是 `main`、`nondet_*` 名称、保留名称，也不在 Lean C 的 C 函数库清单中），且按完整性关卡的同一规则它不是函数库名称时，才会列出。无法读取的程序（工具缺失、工具失败、超时、输出无法解析、文件缺失或读取期间被改动、包含了可编辑文件）显示为 `NOT READ` 并附原因，绝不显示为空列表。每个工具步骤最多 30 秒，整个读取最多 120 秒，与 `verification.timeout_s` 无关；未能及时读取的程序为 `NOT READ`。工具启动前，交互式 `spec approve`（以及文本模式的 `spec review`）向 stderr 输出一行，说明这个上限。`spec approve --yes` 不运行任何工具，只多输出一行，指向 `leanc spec review`。C++ 规格不计算这个列表。

## 命令

| 命令 | 作用 | 创建 run |
|---|---|---|
| `leanc doctor [--no-sandbox]` | 检查工具链、沙箱与 LLM 配置（`--no-sandbox` 跳过沙箱检查） | 否 |
| `leanc init [DIR] [--template safe-array-get] [--force]` | 由模板创建项目 | 否 |
| `leanc spec draft --id ID (--requirement TEXT \| --requirement-file F) [--title T] [--force]` | 需求 → `drafts/<id>/` 中不受信任的草案（exit 40） | 仅日志目录 |
| `leanc spec approve SPEC --by NAME [--note N] [--yes]` | 人工批准（哈希锁定 + 签名） | 否 |
| `leanc spec review SPEC` | 交互式 `spec approve` 的审查画面，但不批准：规格哈希、批准后的改动、受保护文件及其哈希、已批准程序从可编辑代码取得的名称（有已批准程序未被读取时 exit 30；有 `inductive` 段的 C spec 一律如此） | 否 |
| `leanc spec strength SPEC [--max-mutants N] [--time-budget SECONDS]` | 供审查者参考的证据，只支持 C 规格：小幅改动可编辑的 C 代码，列出已批准的测试、harness 或契约放行的改动程序（见下文）；源代码必须已经通过 | 只有日志目录 |
| `leanc spec status SPEC` | 批准状态、签名有效性、批准后的改动（未批准时 exit 40） | 否 |
| `leanc spec show SPEC` | 规范化规格、哈希、生效的 CBMC 检查 | 否 |
| `leanc generate SPEC [--force]` | 为已批准的规格写入 `sources.editable`（exit 0 表示已生成，**尚未**验证；记录的 `status` 是 `UNKNOWN`）。被策略拒绝的回答会连同违规项发回模型，无法解析的回答连同解析错误重试一次：最多 3 次回答，重复的回答会结束生成 | 是 |
| `leanc verify SPEC` | 对当前源代码运行各验证关卡 | 是 |
| `leanc repair SPEC [--max-rounds N] [--no-write]` | 先验证，再进行反例驱动的修复循环（`--max-rounds`：0 到 20） | 是 |
| `leanc run SPEC [--regenerate] [--no-repair] [--max-rounds N] [--no-write]` | 规格检查 → 生成（若不存在）→ 验证 → 修复 → 再验证 → 报告（`--max-rounds`：0 到 20） | 是 |
| `leanc report [RUN\|latest] [--format md\|json]` | 显示某次运行的报告；以该次运行的状态作为退出码；若成功的运行之后文件被修改，显示 STALE 并返回 20（JSON 输出中为 `current_status`）；状态为 `UNKNOWN`（已生成、尚未验证）的 `generate` 运行返回 0 | 否 |

通用选项：

| 选项 | 适用命令 | 作用 |
|---|---|---|
| `--json` | `report` 以外全部 | stdout 只输出单个 JSON 对象，日志写到 stderr |
| `-v` | `report` 以外全部 | 详细日志写到 stderr |
| `--project-root DIR` | spec、generate、verify、repair、run、report | 覆盖项目根目录 |
| `--gates a,b` | spec strength、verify、repair、run | 只运行规格关卡的子集（结果最多 `UNKNOWN`）；对 `spec strength` 是判定改动程序的关卡 |
| `--fail-fast` | spec strength、verify、repair、run | 第一个未通过的关卡之后就停止 |
| `--timeout-scale X` | spec strength、verify、repair、run | 工具超时乘以 X（0.01 到 100）；固定时限不随之缩放，例如 WP smoke test 中每个 prover 的 2 秒与 4 秒 CPU 时间、工具版本探测 |
| `--no-sandbox` | spec strength、verify、repair、run | 不使用 bwrap；动态测试会 `SKIPPED`，结果最多 `UNKNOWN` |
| `--allow-unsandboxed` | spec strength、verify、repair、run | 危险：在没有沙箱的情况下运行不可信的测试程序（只有这个标志能这样做，`leanc.yaml` 不行） |
| `--check-unapproved` | spec strength、verify、repair、run | 对未批准的规格运行关卡，结果仅供参考；状态仍是 `SPEC_UNAPPROVED`（`spec strength` 没有状态，会写明规格未批准） |
| `--provider mock\|openai`、`--mock-dir D`、`--llm-timeout S` | spec draft、generate、repair、run | 选择 LLM |

`leanc spec strength` 给出已批准的检查没有发现的具体程序。它需要一份已经通过各判定关卡的实现，所以在生成之后使用；修改 harness、测试或契约后，也可以在重新批准之前加上 `--check-unapproved` 使用。每个改动程序与当前代码只在一个函数本体内有一处不同：换一个运算符、常量加一、`if` 恒假或恒真、`return 0`、去掉一条语句或一个 `for` 条件，或者函数从第二次调用起立即返回。不能编译的改动，以及优化后（`-O2`）目标文件与原程序相同的改动会被丢弃。其余的先经过编译与完整性关卡，再由判定关卡判定：规格中的 `sanitizer` 和 `cbmc`，或 `--gates` 指定的关卡。`inductive`（会同时加入 `cbmc`）、`wp`、`lean` 只有被指定时才运行，与较便宜的关卡同时指定时，只判定所有较便宜的关卡都通过的程序。改动程序按固定的伪随机顺序取用；最多验证 `--max-mutants` 个（默认 40），超过 `--time-budget` 秒（默认 600）后不再开始新的，但不会中断正在运行的那一个。`--fail-fast` 在第一个未通过的关卡之后跳过该改动程序的其余关卡：较快，但下面第二份列表会不完整。输出写明规格中没有参与判定的关卡，以及没有任何改动版本得到判定的已编译函数（由宏或头文件写成、Lean C 认不出它在源代码中的写法（例如 `int (f)(void) {`）、它的每个改动都被丢弃或拒绝，或运行在轮到它之前就停止），统计每个判定关卡的结果，并列出：

- 存活者：每个判定关卡都通过这个改动程序；
- 某个形式化关卡（`cbmc`、`inductive`、`wp`）通过、但另一个关卡没有通过的程序，例如只有测试发现的改动；
- 没有形式化关卡通过、也没有关卡否定的程序：超时、工具错误，或契约不再得到证明。

存活者不一定是错误的程序：它的行为可能与原程序相同，也可能是已批准的文字没有规定该行为。没有存活者也不表示规格是完整的：只尝试了这些小改动。此命令不改变任何判定、批准或项目文件，无论结果如何都以 0 退出（当前源代码没有通过判定关卡、Lean C 认不出任何可改动的函数，或运行期间批准或可编辑 C 代码以外的所列文件有变化时为 2；规格未批准时为 40）。

## 状态与退出码

| exit | 状态 | 含义 |
|---|---|---|
| 0 | `PROVED` | 必需的 `wp` 关卡证明了已批准的 ACSL 契约与所有 RTE 守卫（smoke test 无异常），且 WP 套用了每一项有语义影响的 `compile.flags` 以及构建的 `char` 符号性。这是 `PROVED` 唯一的来源 |
| 0 | `VERIFIED_INDUCTIVE` | opt-in：满足 `VERIFIED_BOUNDED` 的全部条件，并且必需的 `inductive` 关卡通过。CBMC 以 DFCC 循环契约证明：受保护的 inductive harness 中按原样编写的 `main()` 的每一次执行（每条路径最多调用一次 claimed 函数，即 `inductive.functions` 中的函数），都满足在该路径上执行到的 harness 断言，且只检查强制检查类别；每个带契约的循环都以归纳法证明（进入时与一步之后的 invariant、assigns、decreases）；非 const 的 static 对象从任意值开始，内存分配总是成功。harness 的 `LEANC_ASSUME` 只是被覆盖状态的上界（harness 的其他代码也会缩小它们，且不报告）；未被 claim 的函数与额外的 `verification.checks` 类别只有有界结果；已知缺口见[限制](#限制)。**永远不会升级为 `PROVED`** |
| 0 | `VERIFIED_BOUNDED` | 对已批准的 harness 允许的输入，在 unwind 界限内没有违反；所有循环都已完全展开；harness 不是 vacuous。**永远不会升级为 `PROVED`** |
| 10 | `COMPILE_ERROR` | 编译错误（或在 `warnings_policy: block` 下出现警告） |
| 11 | `STATIC_ANALYSIS_WARNING` | 在 `policy: block` 下有分析器发现，或违反完整性关卡 |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer 报告、退出码或输出错误，或 Lean 测试向量不符 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到具体反例（真实的执行路径，即使 unwind 不足也成立），或 Frama-C/WP 的证明器判定某个证明目标不成立（该失败带有目标的位置，但没有输入或路径）。`inductive` 关卡永远不会报告反例 |
| 20 | `UNKNOWN` | 无法下结论：unwind 不足、harness vacuous、关卡被跳过、只跑关卡子集、没有形式化关卡（C++）、目标未证明、WP 证明所依据的 `compile.flags` 或构建目标的 `char` 符号性未被 Frama-C 套用、`inductive` 关卡为 `INCONCLUSIVE`（循环没有契约、循环契约被拒绝或未证明、性质未证明、探针不可达、函数未声明）；另外，运行期间规格或所列文件被修改而撤回的成功 |
| 21 | `TIMEOUT` | 必需工具超时 |
| 30 | `TOOL_ERROR` | 工具崩溃或输出无法解析，或 `inductive` 关卡为 `ERROR`（CBMC 工具不是经过测试的版本、违反 harness 规则或可信符号规则）；另外，已建立的 provider 在生成过程中出错或生成的代码被拒绝时（`generate`、`run`），`run` 无法为生成建立 provider 时，以及需要修复但无法建立 provider 时（`repair`、`run`；验证的判定保留在 `initial_status` / `verification.status`，原因在 `messages`），也是这个状态 |
| 40 | `SPEC_UNAPPROVED` | 当前的规格与受保护文件没有有效批准 |
| 50 | `REPAIR_EXHAUSTED` | 修复循环结束但没有成功；修复循环不改动工作区 |
| 2 | — | 用法或输入错误。若命令此前已创建运行目录，该次运行会以状态 `TOOL_ERROR` 记录，`report` 对它返回 30（`spec strength` 从不写入运行记录） |
| 70 | — | 内部错误（traceback 写到 stderr） |
| 130 | — | 被中断（Ctrl-C） |

“没找到反例”不等于成功。超时、工具错误、无法解析的结果、被跳过的关卡，都不算成功。必需的 `inductive` 关卡未通过时，结果最好也只是 `UNKNOWN`；所有必需关卡都通过时，必需的 `wp` 关卡给出 `PROVED` 而不是 `VERIFIED_INDUCTIVE`。汇总规则见 [docs/status-semantics.md](docs/status-semantics.md)。

## 关卡规则

这些规则堵住了“关卡通过、但代码其实没被真正检查”的漏洞；仍未堵住的列在[限制](#限制)中。它们都不会把失败变成成功。

| 规则 | 行为 |
|---|---|
| 完整性未通过 | `sanitizer`、`cbmc`、`inductive`、`wp`、`lean` 只在完整性关卡通过后运行，否则为 `SKIPPED`（报告原文：“never executed, model-checked or proved”）；`gates` 不含 `compile` 时同样如此，因为完整性关卡在编译关卡通过后才运行。`static_analysis` 照常运行。状态取自完整性关卡：`FAIL` 得 `STATIC_ANALYSIS_WARNING`，`ERROR` 得 `TOOL_ERROR`，`TIMEOUT` 得 `TIMEOUT`；完整性关卡没有运行时，状态为 `UNKNOWN`。修复循环中，让完整性通过的候选算作进展，即使随后解锁的关卡找到反例，前提是先前已运行的关卡（`compile`、`static_analysis`）没有失去通过、也没有新增失败 |
| 栈帧大小 | 完整性关卡以 `-fstack-usage` 编译每个可编辑文件（先以 `-include` 加入一个锚点函数，再加去掉警告控制后的 `compile.flags`，最后是 `-O0 -fno-lto -fembed-bitcode=off`），读取 clang 写出的栈帧大小：超过 1 MiB 的栈帧为 `STACK_FRAME_TOO_LARGE`，clang 标为 `dynamic` 的栈帧（运行时才分配的栈：VLA、`alloca`、`_alloca`）为 `UNBOUNDED_STACK`。锚点让 clang 为每个生成代码的文件写出栈用量文件；没有写出时（例如 `-emit-llvm`）或编译的退出码不是 0，完整性关卡为 `ERROR`。VLA / `alloca` 检查（`UNBOUNDED_STACK`）以三种方式编译每个文件（与前面完全相同的命令不再重复运行，每种方式各自判定同一结果）。第一次带上 `compile.flags`，失败即关闭：只有每一行错误都是解析得出的 VLA / `alloca` 诊断时才算通过。第二次把 `compile.flags` 中的系统 include 选项（`-isystem`、`-idirafter`、`-iwithsysroot` 等）改成放在规格 include 目录之后的 `-I`，保持它们在 `compile.flags` 中的顺序，并去掉 `--system-header-prefix=`；`-idirafter` 的目录因此会先于工具链自己的头文件被搜索，所以这次运行可能在正式构建能编译的情况下编译不过。第三次不带 `compile.flags`，与旧版相同，同样失败即关闭，所以只靠某个 `compile.flags` 项才能编译的文件会得到 `ERROR`：include 目录请放在 `sources.include_dirs`，宏请放在 `compile.defines`。只有第二次运行只增加违规而不会失败：它编译不过时，它输出的 VLA / `alloca` 诊断仍算作违规，其他错误行被忽略；但它超时或编译器无法运行时仍然算数。因此系统 include 选项、module map 与强制包含头文件中的 pragma，都无法隐藏不带它们时会被报告的 VLA，而编译器自己的系统头文件（libstdc++）仍是系统头文件 |
| 三字符序列 | 可编辑的 C 代码中任何位置（包括注释与字符串字面量）出现三字符序列（`??/`、`??=` 等）即为 `TRIGRAPH`：clang 在 ISO C 模式（`-std=c17`）下以及 Frama-C（它的 gcc 以 `-std=c11` 运行）会替换三字符序列，CBMC 以 gcc 的 gnu 模式预处理则不会，所以注释结尾的 `??/` 只会对其中一方隐藏下一行。原始字符串前缀（`R"`、`u8R"`、`LR"` 等）为 `TOOL_DIVERGENCE`：gcc 的 gnu 模式把它读成原始字符串字面量，clang 在 C 中读成标识符加字符串。字符串或字符字面量带 `L`、`u`、`U` 或 `u8` 前缀，在含 `cbmc` 或 `wp` 的规格中，出现在可编辑源码中，或出现在可编辑单元及其头文件行宏展开之后，均为 `TOOL_DIVERGENCE`；修复无法改动受保护头文件，因此那里的这类发现会以 `REPAIR_EXHAUSTED` 结束。`cbmc` 与 `inductive` 关卡还会读取各自的 `cbmc --preprocess` 文本：其中任何一行上带前缀的字面量，无论 linemarker 或 `#line` 指名哪个文件（例如在 harness 中用 `L ## s` 拼接出的），均为 `ERROR`（`TOOL_ERROR`）。原因：CBMC 对这类字面量的解码与 clang 不同（非 ASCII 源字节、`u8` 中大于 0x7f 的转义、`u` 字面量中大于 U+FFFF 的字符不拆成代理对、`u'c'` 的类型）。`#elifdef` / `#elifndef`（C23）是 `TOOL_DIVERGENCE`：clang 与 CBMC 的 gcc 会处理它们，Frama-C 的 gcc `-std=c11` 不会。`__FILE__` 也是 `TOOL_DIVERGENCE`，因为 `-fmacro-prefix-map=` 只改变 clang 的值 |
| 类型选择与隐藏调用 | 完整性关卡在可编辑代码中以及宏展开之后（因此受保护头文件的宏在可编辑代码使用处也会被抓到）拒绝：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type` 为 `TOOL_DIVERGENCE`（CBMC 5.95.1 与 clang 可能选择不同的关联：`long x` 时 `_Generic(x, long: 1, long long: 2)` 在 clang 下为 1、在 CBMC 下为 2）；`mode` 属性为 `TOOL_DIVERGENCE`（CBMC 忽略它：`mode(QI)` 类型在原生构建中为 1 字节，在 CBMC 中为 4 字节）；`cleanup` 属性为 `CONSTRUCTOR`（CBMC 与 Frama-C 都不会调用清理函数，所以其中的访问从未被检查） |
| 外部符号（C） | 完整性关卡读取每个可编辑单元的 clang AST（`-ast-dump=json`，使用编译关卡的选项，去掉 `-save-temps`），以及 harness 和 inductive harness（各以语言标准与 CBMC 的 gnu 模式）、测试驱动程序（语言标准）和每个可编辑单元（CBMC 的 gnu 模式）预处理文本中的系统头文件部分。它还对受保护头文件声明的名字运行一次 gnu 模式的 clang 探测（`-undef -fno-gnu-keywords -fno-asm`，与 `compile.flags` 无关）。外部定义必须是目标函数，或受保护头文件在文件作用域以外部链接声明的函数或对象（宏、`static` 或 `static inline` 辅助函数、结构体成员、形参都不算）。它不得是库名字（目标函数也不例外），否则为 `SYMBOL_OVERRIDE`。使用库名字的目标函数有单独的消息：受信任的代码（harness、CBMC 的库模型、系统头文件的内联函数）可能按这个名字调用库函数，这时就会运行可编辑的函数体，所以修复方法是在 spec、受保护头文件、harness 和测试驱动程序中给目标函数改名并重新批准（`leanc spec approve`）；只编辑可编辑文件无法修复。目标函数是 `main`、`nondet_*` 名字、保留名字或在 Lean C 的 C 库列表中（例如 `write`）时，以前就已被拒绝，仍然使用原来较短的消息；修复方法同样是改名。一个名字是库名字（取第一个匹配的理由），如果它在 Lean C 的 C 库列表中、是 ISO C17 库名字、是 CBMC 5.95.1 有模型的函数或其模型内部定义并调用的函数（`pthread_mutex_cleanup`、`pthread_rwlock_cleanup`）、由 harness、inductive harness、测试驱动程序或可编辑单元的系统头文件声明、是 clang 在该单元中或在 gnu 模式探测中认识的 C 库内建函数，或者（最后）在固定的 glibc 2.39 列表中（glibc 头文件对 clang `-std=gnu17 -D_GNU_SOURCE`、gcc `-std=gnu17 -D_GNU_SOURCE` 或 clang `-std=gnu99 -D_XOPEN_SOURCE=600` 声明的、或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以默认符号版本导出的 3,011 个名字，由 `python -m scripts.glibc_names` 重新生成）。受保护头文件声明的保留名字（`__x`、`_X`）永远不是项目 API：可编辑代码直接调用它为 `DANGEROUS_IMPORT`，但受保护头文件自己的宏或 `static inline` 辅助函数仍然可以调用它（见下文）。导入必须在允许清单中、由另一个可编辑文件定义、由受保护头文件声明且既不是库名字也不是保留名字，或者只经由受保护头文件自己的宏或 `static inline` 代码到达：对函数，头文件文本必须写出 `name(`；对对象，该名字不得在可编辑文本中任何地方被声明。否则为 `DANGEROUS_IMPORT`。仅因受保护头文件把它声明为项目 API 而被接受的名字，以及受保护头文件自己的宏或 `static inline` 代码调用、且不因其他理由是库名字的保留名字（不论在哪里声明，或完全没有声明），在没有其他可编辑文件定义它时，还必须由 spec 指定的每个原生驱动程序（`tests.driver`、`lean.vectors.driver`）定义，即使 `gates` 不含构建该驱动程序的关卡，否则原生程序会从系统库取得它；完整性关卡用 sanitizer 构建的编译选项加 `-c`（去掉 `-save-temps`）编译 spec 指定的每个原生驱动程序，并用 `nm` 读取它的外部定义（弱定义和公共定义也算）；sanitizer 关卡与 Lean 向量链接这个目标文件。否则为 `DANGEROUS_IMPORT`，并有单独的消息：它指出声明该名字的头文件（或说明只有受保护头文件的代码调用该名字）和缺少定义的驱动程序，首先建议在可编辑文件中定义它（保留名字除外），其次是在驱动程序中定义它（保留名字还要在 harness 中定义）并重新批准；受保护头文件只给出原型的库函数有单独的消息，它首先建议从受保护头文件自己的宏或 `static inline` 辅助函数调用它，只有当这个名字本应是项目函数时才建议改名。受保护头文件声明了该名字时，消息会说明修复需要修改受保护文件并重新批准（`leanc spec approve`）。clang 运行失败或输出无法读取时为 `ERROR`，超时为 `TIMEOUT`。可编辑代码定义了验证 harness 也在不同文件和行定义的函数或对象时，`cbmc` 关卡为 `ERROR`（`TOOL_ERROR`，退出码 30） |
| 库函数（C） | 可编辑代码可以调用 `abs`、`bzero`、`calloc`、`fprintf`、`fputs`、`free`、`labs`、`llabs`、`malloc`、`memcmp`、`memcpy`、`memmove`、`memset`、`printf`、`putchar`、`puts`、`realloc`、`strcat`、`strchr`、`strcmp`、`strcpy`、`strlen`、`strncat`、`strncmp`、`strncpy`、`strrchr`，并使用 `assert`、`errno`、`stdout` 和 `stderr`。`fputc`、`memchr`、`putc`、`strnlen`、`strstr` 也被接受，但 CBMC 5.95.1 没有它们的函数体，调用后 `cbmc` 关卡只会是 `INCONCLUSIVE`。其他库函数被拒绝时，消息会给出可行的做法：只从受保护头文件自己的宏或 `static inline` 辅助函数调用它；CBMC 没有模型时（`qsort`、`snprintf`、`strtoul`）还要在 harness 中定义它。这两个文件都要批准，因此该函数体成为规格的一部分。`<ctype.h>` 的宏（`isdigit` 等）在这样的辅助函数中也会被拒绝，因为它们展开后访问 CBMC 没有模型的字符表：请写范围比较。`_GNU_SOURCE` 之类的特性测试宏要放在 `compile.defines`，不要写在源代码中。`T a[n][k]` 这样的参数是 `UNBOUNDED_STACK`，CBMC 5.95.1 也会因此中止：请传入一维指针和各个大小 |
| 快照时间 | Lean C 把源码复制到运行的 `snapshot/`，并给其中每个文件各自不同的整秒修改时间。gcc（`cbmc --preprocess`、`goto-cc`、Frama-C）在之前打开过的某个文件大小相同、字节相同（忽略开头的 UTF-8 BOM）、秒数相同且已被标为 `#pragma once` 或被 `#import` 时，会跳过该文件；clang 则会进入。两个副本若在同一秒写入，第二个字节相同的 `#pragma once` 头文件就只会对 CBMC 消失。在含 `cbmc` 或 `wp` 的规格中，integrity 会再次检查这些时间：两个快照文件落在同一秒即为 `ERROR`（`TOOL_ERROR`）。每个列出的名称都单独复制，所以在项目中是同一文件硬链接的两个列出文件，在任何规格中都是 integrity `ERROR`：通过这两个名称引入的 `#pragma once` 头文件，项目构建只进入一次，快照构建则进入两次 |
| 自循环（CBMC） | verify 与 vacuity 运行在 `--unwinding-assertions` 之后传入 `--no-self-loops-to-assumptions`。没有它时，CBMC 会把跳回自身的循环（`for (;;) {}`、`while (1);`、`L: goto L;`、`while (k > K) {}`）变成假设并丢弃到达它的路径，于是在允许的输入上原生会卡住的代码也会得到 `VERIFIED_BOUNDED`；有了它，这种循环会使展开断言失败（`INCONCLUSIVE`，状态 `UNKNOWN`） |
| 只读已批准文件 | 只有当关卡所运行的已批准程序在没有可编辑文件时仍然相同，关卡才会通过。每次运行都有一个只含受保护文件的 `approved/` 目录。在 `cbmc` 与 `inductive` 关卡中，`cbmc --preprocess` 从该目录再读一次 harness，输出的文本必须相同。在 `sanitizer` 关卡与 Lean 测试向量中，clang 在该目录中用同一命令再编译一次驱动程序，写出的目标文件字节必须相同；这涵盖 `#include`、`__has_include`、包含搜索顺序、`.include` 与 `.incbin`（使用 `__TIME__` 的驱动程序以固定时钟比较）。harness 或驱动程序进入可编辑文件，或以经过 `/proc` 或 `/dev` 的路径进入任何文件，都会被指名拒绝（harness 使用这样的路径时，`cbmc` 关卡的文本比较（见下文“程序文本”）先使结果为 `UNKNOWN`）。出现差异为 `ERROR`（`TOOL_ERROR`），超过时限为 `TIMEOUT`；测试失败、反例或尚未完成的证明仍照常报告，差异则以诊断（规则 `editable-dependence`）列在旁边，除非关卡在这项比较之前就已停止（例如契约文件被拒绝）。编辑可编辑文件无法消除它，因此 `run` 与 `repair` 此时不调用 provider。有些诚实的项目会被拒绝：`#include` 可编辑源文件的 harness 或驱动程序（unity 或白盒构建），以及文本取决于某个可编辑文件是否存在的已批准文件；若要调用可编辑文件的函数，请在受保护头文件中声明它，并去掉可编辑文件中的 `static`；已批准文件所需的宏、类型与表格请放进受保护头文件。没有 bwrap 时，内联汇编中指向项目或运行目录的路径不会被发现 |
| 驱动程序的定义（C，Linux） | 测试与 Lean 测试向量必须运行已批准驱动程序自己的函数与对象。可编辑代码定义了原生驱动程序以弱符号或 common 符号定义的名称时，完整性关卡报告 `SYMBOL_OVERRIDE`，因为链接器会采用可编辑代码的定义；驱动程序中目标函数的弱桩函数也算。之后驱动程序的目标文件在链接时输出 GNU ld 的链接映射，只有当驱动程序定义的每个外部名称在程序中都位于它自己的节与偏移处，而且没有链接器脚本参与时，`sanitizer` 关卡与 Lean 向量才会通过：`compile.flags` 中没有 `-T` 选项，也没有内容多于 `INPUT` 与 `GROUP` 的文本文件函数库。链接器脚本可以改绑、清空或丢弃驱动程序或 sanitizer 运行时的定义，而链接映射不会全部显示。其他情形为 `ERROR`（`TOOL_ERROR`）；测试失败仍照常报告。结果在 `details["driver_bindings"]`；其中 `replaced` 是被 sanitizer 运行时或链接器自己取代的驱动程序定义（弱定义的 `xdr_int`、`_end`）：没有测试因此失败时关卡仍会通过。C++ 与 Linux 以外的系统显示 `not checked`。Lean C 只读取 GNU ld 的链接映射，所以由其他链接器链接的程序（`-fuse-ld=lld`，或 clang 自身默认使用其他链接器）在测试通过时结果为 `ERROR`。会被拒绝的诚实项目：驱动程序带有本就要由可编辑代码取代的弱默认定义、头文件以 `-fcommon` 共享暂定定义的对象、选择其他链接器的 spec，以及任何链接器脚本，包括只安排节或只定义常量的脚本 |
| 共享定义（CBMC，C） | 受保护头文件可以定义具有外部链接的函数或对象，而 harness 与可编辑代码都会编译它。CBMC 对所有单元只保留一个函数体，原生测试驱动程序也可能绑定到可编辑代码的那一份。`cbmc` 关卡在每个单元的符号表中比较这类定义的类型与值，并追踪它使用的文件内局部名称与类型；对两个可编辑文件都定义的函数也是如此。出现差异，或其中一个文件的其他代码也使用它所用的非 `const` 文件内局部对象（或指向非 `const` 复合字面量的文件内局部对象）时，关卡不会得到 `PASS`（`ERROR`，规则 `shared-definition-differs`，`details["shared_definition_problem"]`）；反例仍会报告。若可编辑文件输出受保护头文件的 `inline` 函数，而其函数体用到该文件声明的文件内局部名称、非 `const` 的文件内局部对象（不论其他代码是否使用；`static const char *names[]` 是，`static const char *const names[]` 不是），或无法判断来源或 `const` 的文件内局部名称（以 `##` 组成的名称、只通过 typedef 得到的 `const`），完整性关卡报告 `SYMBOL_OVERRIDE`。头文件声明的数组没有大小，而可编辑文件在包含该头文件之前就定义了它的大小，也算作差异；请在 `#include` 之后定义。在头文件中使用 `static inline` 可避免这两种情形 |
| vacuity 构建（CBMC） | 在任何 CBMC 运行之前，每个可编辑源文件和 harness 都在没有 `-DLEANC_VACUITY_CHECK` 的情况下预处理一次（`cbmc --preprocess`，使用 `SOURCE_DATE_EPOCH` 设为运行开始时读取的一次时钟值，因此该次运行的所有 CBMC 文本具有相同的 `__DATE__` 与 `__TIME__`，且 `__DATE__` 即构建日期；`__TIME__` 仍可能与编译关卡相差两者之间的秒数，而在编译关卡之前跨越午夜的运行会得到两个日期），之后若有 vacuity 运行，再在有该宏的情况下预处理一次。文本写入 `build/cbmc/verify/` 和 `build/cbmc/vacuity/`（`<path>.i`），verify、coverage 和 vacuity 运行只读取这些文件（含有 CBMC 可能读法不同的枚举的单元则读取“枚举操作数（CBMC）”一行所述的副本），因此无论 harness 从时钟或文件系统读取什么（例如对运行输出使用 `__has_include`），每次运行检查的都是被比较过的文本。`cbmc --preprocess` 即使预处理器失败也以 0 退出，因此 stderr 上的 `PREPROCESSING ERROR` 行（`#include` 了不存在的文件、`#error`）、不是有效 UTF-8 的输出（例如字面量中的 Latin-1 字节 `é`：`.i` 文件保存的字节会与被编译的源文件不同）以及没有源文件本身 linemarker 的输出，同样是 `ERROR`（`TOOL_ERROR`）。CBMC 自带的函数库模型以 CBMC 的默认设置预处理：`compile.flags` 与 `compile.defines` 中的 `-D` 和 `-I` 只作用于项目的代码，因此模型看不到对它所检查的宏的 `-D`（例如 `MAP_UNINITIALIZED`，`mmap` 模型把它当作 0），也看不到 `-I` 用来取代系统头文件的头文件。把代码位置上的每个 `LEANC_REACH` 展开（同一行上的 `__CPROVER_assert(0, "leanc_reach:" "label")`，字符串字面量内的文本不算，经由 `.` 或 `->` 调用的也不算）替换为 `((void)0)` 之后，一个单元的两份文本必须完全相同。否则关卡为 `ERROR`（`TOOL_ERROR`），且不启动任何 CBMC 运行：直接或通过字符串化探针依据 `LEANC_VACUITY_CHECK` 分支的 harness，会显示到达探针的是另一个程序，而不是被验证的程序。vacuity 文本中的每个这样的位置，都需要在它的文件、行和标签上有一个属于它自己的已报告探针（CBMC 丢弃的代码里通过别名写的探针不会被报告）；没有的位置即为 vacuous harness（`INCONCLUSIVE`，状态 `UNKNOWN`）。vacuity 运行只判定探针（以 `cbmc --show-properties` 列出、以 `--property` 选取），不会再证明一次其他断言；列表无法读取，或 CBMC 对某个选取的探针没有给出结果或无法判定时为 `ERROR` |
| 未到达的代码（CBMC） | 该关卡通过时，一次 `cbmc --cover location` 运行会在验证假设中列出没有任何执行到达的代码：可编辑源文件与 harness 文件中（至少）从未进入的函数与含有从未到达的代码的行。它从不改变判定。位于这种 harness 行上的断言只是因为没有执行去计算它才成立，而关卡仍会通过：这不是拒绝的理由，因为正确的函数可能从不走这条路径（界限排除了所有错误时的 `if (rc != OK) assert(out == NULL)`），而证明某一行不可到达，CBMC 所需的时间可能超过整个验证。必须到达的分支请放入 `LEANC_REACH`。每一行只看其中最先的代码，因此写在一行上的 `if (rc != OK) assert(out == NULL);` 不会列出。同样不会列出：阻断所有路径的假设之后的代码、与函数右花括号同在一行的代码、没有任何地方引用的 static 函数、带有 `__CPROVER_HIDE` 标签的函数、头文件中的断言、`p` 从不成立的蕴含式 `assert(!p \|\| q)`。该运行的时限为 verify 运行所用的时间（至少 10 秒）；失败或被中止时，报告写明 `not determined`。`verification.coverage: true` 让它使用完整时限，并加上覆盖率表 |
| 进入的文件（CBMC） | 对每个可编辑源文件，该关卡还会以编译关卡的选项（与 integrity 相同）加上 `-dI -H -fshow-skipped-includes` 运行 `clang -E`，于是 clang 会在文本中标出每条 include 指令，并列出每条指令解析到的文件，包括因已包含而跳过的文件。该关卡按顺序把这些 include 与 `cbmc --preprocess` 文本进入的文件（linemarker 标志 1；只有 `<built-in>`、`<command line>` 与 `<command-line>` 不算文件）比较。每个路径都从快照（工具的工作目录）解析；经由 `/proc` 或 `/dev` 的路径（例如 `/proc/self/cwd/...`）无法按工具看到的方式解析，为 `ERROR`。快照中的文件按项目路径计入，其他文件按完整路径计入，位于快照、运行目录与项目根目录之外的系统头文件会被略去（clang 与 gcc 各带一份）。clang 进入的每个文件都必须是 CBMC 的 gcc 接下来进入的文件。在 clang 因同一文件已包含而跳过的地方，gcc 可能会再次进入该头文件（gcc 按目录查找 include guard）；只有当这次进入没有输出文本，且该单元的项目文件中没有 `??/` 或 `??=` 三字符序列或原始字符串字面量（两个预处理器的读法不同）时，才略去这次进入。其他情况都在任何 CBMC 运行之前即为 `ERROR`（`TOOL_ERROR`）：改变 clang 所进入项目文件的、CBMC 未收到的包含搜索选项（`-iquote`、`-isystem`、`-idirafter`、`-F`、`-iprefix` / `-iwithprefix`、`-fms-compatibility` 等）、module map 或 gcc 跳过的头文件，否则会让 CBMC 检查与 clang 编译的不同的文本。只有在该单元的项目文件都不自行写入行标记时，工具的输出才显示它们读了哪些文件，因此这类文件中的 `#line`、GNU linemarker 或 `??=` 三字符序列为 `ERROR`。在含 `cbmc` 或 `wp` 的规格中，作为包含搜索路径的文件（header map：clang 会读取，gcc 会忽略）是 integrity `ERROR`。以 `<` 开头或含控制字符的规格路径会被拒绝，`compile.flags` 也不得含 `-working-directory`，因为该比较从工具的输出读取文件名。`inductive` 关卡需要 `cbmc`，并会再次预处理每个可编辑源文件；其文本必须与 `cbmc` 关卡检查过的文本（`build/cbmc/verify/`）逐字节相同，否则为 `ERROR`，因为两个关卡之间预处理器能看到的文件可能已改变；由“枚举操作数（CBMC）”一行转换的单元随后编译 `cbmc` 关卡转换后的副本 |
| 程序文本（CBMC） | 该关卡随后比较文本本身：对每个可编辑源文件和 harness，比较 clang 的文本与 `cbmc --preprocess` 文本中属于项目文件的行。harness 由 `clang -E` 读取一次，使用编译选项、该标准的 gnu 变体、`-D__CPROVER__` 与 Lean C 的包含目录，它进入的文件也按上一行比较。记号相同即为一致；以下写法视为相同：值与类型相同但写法不同的数字（`2147483647` 与 `0x7fffffff`，两个编译器的 `DBL_MAX`）、glibc 的 `assert` 展开成的两种形式，以及 `#pragma clang diagnostic` / `#pragma GCC diagnostic` 行。其他差异只有在 clang 把两份文本编译成相同的未优化 LLVM IR（带 address、未定义行为与整数 sanitizer 的检测代码）、且两份文本都没有写出非 `static` 的 `inline` 函数（其函数体不一定在 IR 中）或 `no_sanitize` 时才接受。若项目文件定义或取消定义了一个宏，而项目之外的头文件在其后读取它（`<stdint.h>` 之前的 `__uint16_t`），也要求相同的 IR；`_GNU_SOURCE` 等特性测试宏与 `NDEBUG` 除外。否则该关卡不能通过：结果是 `INCONCLUSIVE`（`UNKNOWN`，原因代码 `project_text_differs`，列在 `details.project_text`），而反例仍是反例。常见原因是受保护头文件或 harness 检测 `__clang__`、`__GNUC__`、`__STDC_VERSION__`、`__OPTIMIZE__`、`__CPROVER__` 或 `__has_include`，或含有三字符序列。`inductive` 关卡以同样方式比较它的 harness，有差异时为 `ERROR` |
| 进入的文件（WP） | Frama-C 以 `gcc -E -C` 预处理，其后依次是作为 `-I` 的 `sources.include_dirs` 与 Frama-C 自己的参数（机器模型、自带的 libc、`compile.defines`），因此快照根目录（`-I.`）与 Frama-C 的 libc 都不会先于项目的包含目录被搜索。Frama-C 会保留其预处理文本，该关卡对每个可编辑源文件将其与 clang 的 include 记录比较，方式与 CBMC 相同，只是只比较快照中的文件：Frama-C 以自带的 libc 代替系统头文件，因此快照之外的文件无法与 clang 的对应。该单元的项目文件含 `#elifdef` 或 `#elifndef`（Frama-C 的 gcc `-std=c11` 会忽略它们）时为 `ERROR`。缺少文本或有任何差异时，在读取证明结果之前即为 `ERROR`（`TOOL_ERROR`），例如 gcc 跳过的头文件、与 Frama-C 的 libc 内部包含的头文件同名的项目头文件（`include/strings.h`，Frama-C 的 `string.h` 会包含它），或经由 `/proc` 或 `/dev` 的路径。比较前先将两个文本中的注释替换为空白（gcc `-C` 会保留注释，注释中的一行可能看起来像 linemarker），且不合并以反斜杠结尾的行。名称以 `__fc_` 开头的快照文件（Frama-C 自身头文件的前缀，例如 `__fc_machdep.h`）为 `ERROR`，因为项目的包含目录现在排在最前面。项目路径含字母、数字与 `_ . / + - @ ,` 以外的字符（空格、引号或其他 shell 字符）时，在 Frama-C 运行之前即为 `ERROR`：Frama-C 会把其临时目录不加引号地传给预处理命令。随后 Frama-C 为注解处理重新词法分析其预处理文本，并解析结果（保留下来的 `.pp` 文件）。ACSL 注解与 gcc `-dD` 宏行以外的每一行都必须相同，否则该关卡为 `ERROR`：Frama-C 的这一步会把最后一个记号是反斜杠的 `#define`，或位于行中间的 `#define`，当成宏，并丢弃被并入其中的代码。注解的边界按 Frama-C 的 C 解析器读取 `.pp` 的方式判定（`//@` 注解在其行尾结束，`/*@` 注解在第一个 `*/` 处结束），而不是按注解处理那一步的方式；未在本行结束的字符串或字符字面量为 `ERROR`：那一步会把 `//@` 注解中未闭合的引号延续到之后的代码行。|
| 程序文本与大小常量（WP） | 所有目标都已证明之后、重做 smoke test 之前，将每个可编辑源文件与构建比较。`clang -E` 以编译选项再读取它一次，但以 Frama-C 的机器模型与 C 库代替系统头文件，使库宏（`SIZE_MAX`、`assert`）的展开与 Frama-C 相同。项目文件的记号必须与 Frama-C 所证明的文本相同，值与类型相同但写法不同的数字除外；注释、gcc 的 `-dD` 宏行与 Frama-C 的 `assert` 中的行号不参与比较。clang 为构建读到的文本，必须与这次读取在相同的项目行上有代码，并有相同的项目 `#define` 与 `#undef` 行，因此头文件按 C 库选择的分支（`__GLIBC__`、`__has_include`）也会被发现。两次读取使用不同的 C 库，因此项目不得提供库会读取的名称。下列情况都会被拒绝：项目宏在包含用到该名称的系统头文件之前被定义或取消定义，因为它可能改变库类型（在 `<stdint.h>` 之前写 `#define __UINT16_T unsigned char`），或经由 Frama-C 头文件中的注解改变库函数的契约；`compile.defines` 中有这类头文件用到的名称；项目宏（无论在何处定义）被某个库宏用到（`#define SCHAR_MAX 3` 只对 Frama-C 改变 `CHAR_MAX`），或可由库宏拼接而成（`UINTMAX_C(W_)`）；声明了库宏所用的保留名称（局部的 `__fc_errno` 或 `__errno_location` 会对其中一个工具取代 `errno`）；以及 `#pragma pop_macro`，它在预处理文本中不留下任何一行。特性宏与 `NDEBUG` 除外。项目文件中的注解也必须一致：clang 以该处有效的宏展开每条注解，结果必须与 Frama-C 解析到的注解相同，并位于代码中的同一位置。有差异时为 `ERROR`（`TOOL_ERROR`，附原因代码 `project_text_differs`，列在 `details.project_text`）。接着按下面 CBMC 一行的方式核对所证明的项目代码中每个 `sizeof`、`_Alignof` 与 `offsetof`：clang 从构建的文本计算值，Frama-C 必须接受自己文本的一份副本，其中每个这样的表达式都与它的值核对。Frama-C 算出不同的常量时为 `ERROR`（`constant-agreement` 诊断）：`sizeof(va_list)` 在 clang 中为 24、在 Frama-C 中为 8。其他判定都不经过这些步骤；含有 Frama-C 不套用的 `compile.flags` 的规格本来就不能是 `PROVED`，也不经过。不比较：ACSL 注解中的 `sizeof`、在 C 库检测下没有自己声明的单独注解、在编译器检测下包含的系统头文件、库宏展开成的内容、库类型的宽度与有无符号、没有以这些词写出的大小 |
| smoke test（WP） | WP 的 smoke test 寻找矛盾的契约、死代码或死循环：prover 推出 `false`，或控制流永远到不了该语句（例如每个分支都返回的 `switch` 之后的 `return`），就是失败，结果是 `UNKNOWN` 并指出该行。每个 smoke test 中每个 prover 有 2 秒。这是墙钟时间，繁忙的机器会削弱它，因此所有目标都证明之后，Frama-C 会为每个列出的 prover 再运行一次，这时 prover 在每个 smoke test 中有 4 秒 CPU 时间，不论实际要等多久。每次 Frama-C 运行最多 `wp.timeout_s`。这时找到的矛盾与一般 smoke test 失败一样是 `UNKNOWN`；没能及时完成的运行是 `TIMEOUT`；prover 崩溃或内存不足是 `TOOL_ERROR`。所列 prover 在这些限制内都推不出的矛盾不会被发现 |
| `__CPROVER_` 名称（CBMC） | verify 运行之后，预处理单元的 `cbmc --show-symbol-table`（若之后有 vacuity 运行则用 vacuity 单元，因为只在探针位置使用的名称在 verify 单元中未被使用而被丢弃）中不能有位于源文件里、名称以 `__CPROVER_` 开头的符号（函数、参数、局部变量、全局变量、typedef；看基本名称或最后一个 `::` 部分）。参数 `void (*__CPROVER_assert)(int, const char *)`、这种类型的局部变量或 `__CPROVER_assert` 的定义，会让 `LEANC_REACH`、`LEANC_ASSUME` 和 Lean C 插入的检查调用 harness 代码；这样的程序为 `ERROR`（`TOOL_ERROR`）。归纳关卡对它两个构建的链接后符号表套用同一规则。块作用域内重新声明内置函数也会被拒绝 |
| CBMC 丢弃的词（CBMC） | CBMC 5.95.1 把 `__aligned`、`__aligned__`、`__cdecl__`、`__clrcall`、`__w64`、`_cdecl`、`_fastcall`、`_stdcall` 当作它会忽略的关键字，把 `__CPROVER_thread_local` 当作存储类关键字，而且不给任何消息；clang 18 则把它们都编译成普通名称。对那八个被忽略的词实测：以这些词命名的结构体字段不会出现在 CBMC 分析的结构体里（`sizeof` 和其后的偏移量就与编译出的程序不同），参数会失去名称，没有初始值的变量会消失，以这些词命名的 struct、union 或 enum 标签会连同用它声明的变量一起消失，以这些词命名的最后一个枚举常量会消失，`a + __w64 + b` 被读成 `a + (+b)`。`typedef size_t __CPROVER_thread_local;` 会让每个使用该 typedef 的声明变成 `int`。其他测量过的用法是 CBMC 解析错误（有初始值的变量、函数名、标号、带值的枚举常量、名为 `__CPROVER_thread_local` 的字段）。在 CBMC 分析任何东西之前，`cbmc` 关卡在 `cbmc --preprocess` 为每个单元（每个可编辑源文件和 harness，连同它们包含的所有头文件，也包括 vacuity 文本）输出的文本中，按完整标识符查找这些词。命中即为 `cbmc-silent-word` 诊断，`cbmc` 为 `ERROR`（`TOOL_ERROR`）。查找读的是字符而不是 C 记号，所以拼出这些词的字符串字面量、`#pragma` 行或文件名也会被拒绝：按 C 词法跳过字面量的查找，会漏掉 `__attribute__((note('??/'')))` 之后被丢弃的字段，而 clang 和 CBMC 都把那段文本读作代码（实测）。唯一的例外是作为属性名的 `__aligned__`：紧接在 `__attribute__((` 或 `__attribute((` 的 `((` 之后，或在该列表中的逗号之后，并且它在列表中之前只有名称、数字、逗号、圆括号、`*`、`+`、`-` 和空白，往回最多 256 个字符，而且该 `__attribute__` 所在行在它之前没有 `#`（往回最多 4096 个字符）；系统头文件会这样用。这里的空白指空格、tab 或换行（在换页、垂直制表或回车字符之后，该名称会被报告）；`__attribute__` 与它的两个圆括号之间可以有空白，只要 `__attribute__` 的起点在列表之前最多 64 个字符。`#` 这个条件来自实测：`#pragma` 行可以以 `__attribute__((` 结尾，下一行名为 `__aligned__` 的字段 clang 会保留，CBMC 会丢弃。`__cdecl`、`__fastcall`、`__stdcall`、`__thiscall`、`__vectorcall` 不在清单中：clang 18 和 CBMC 一样会丢弃它们。清单已对照 CBMC C 扫描器的 281 个标识符形关键字（取自 CBMC 6.6.0 的源码；手头没有 5.95.1 的源码），每个词分别作为变量、参数、字段和 typedef 名称测量：除清单外，clang 保留为名称而 CBMC 不给消息就改掉的词只有严格 `-std` 下的 `asm`；gcc 会拒绝那段文本，`cbmc` 关卡随之为 `INCONCLUSIVE`（对 harness 和受保护头文件中的 typedef 实测）。已知限制，本规则检测不到（在可编辑源文件及其头文件中，这些对齐差异由下面的记录布局比较拒绝；在 harness 中只比较程序文本写出的大小）：CBMC 忽略不带参数的对齐属性（`__attribute__((__aligned__))` 或 `((aligned))`：clang 对齐到 16，CBMC 不对齐），它对其他对齐要求的读法也与 clang 不同；实测：结构体成员上参数是表达式而不是数字时会被忽略（`__aligned__(4 * 2)` 或 `aligned(4 * 2)`：clang 的 `sizeof` 是 16，CBMC 是 2），用作成员的 typedef 上的这种属性和 `_Alignas(long)` 也一样，而同一成员上有两个对齐属性时，CBMC 取最后一个，clang 取较大的；以及让 clang 与 CBMC 读到不同文本的已批准文件（受保护头文件或 harness；本规则看不到，由程序文本比较拒绝），在受保护头文件中实测了两种做法。三字符组：clang 的 ISO 模式会替换它们，CBMC 使用的 gcc 预处理不会，所以在 `//??/` 之后两者对哪些文本是代码看法不同；预处理文本里可以是一个真正的 `__aligned__` 属性，而 clang 编译的是同名字段，同样的分歧不用清单中的任何词也能造成假成功。`#pragma` 行里的宏：写在 `#pragma redefine_extname a b` 之后的宏，gcc 的预处理会把它的展开结果当成代码打印出来，而 clang 和 gcc 作为编译器都忽略这些多余的记号；只存在于那段输出文本中的字段不用清单中的任何词就是假成功，而这样打印在 `((__aligned__))` 之前的 `__attribute__`，会让 clang 的同名字段在本规则读的文本里变成真正的属性（本规则不报告）。用 `__aligned__` 测量的两种写法关卡都不会通过：gcc 拒绝声明中间的 pragma（`INCONCLUSIVE`），或 CBMC 无法解析那段输出文本；目前不知道任何用清单中的词而能通过的写法 |
| 两个前端读法不同的词 | 适用于含 `cbmc` 或 `wp` 的规格。每一组都用 clang 18 与 CBMC 5.95.1 测量过；在有本规则之前，它们都能得到 `VERIFIED_BOUNDED`，而编译出的程序有越界访问。clang 丢弃而 CBMC 保留为名称的词：`_Nonnull`、`_Null_unspecified`、`_Nullable`、`_Nullable_result`、`__pascal`、`__regcall`、`__arm_streaming`、`__arm_streaming_compatible`、`__module_private__`（`long __pascal (slot);` 对 clang 是声明 `slot`，对 CBMC 是声明函数 `__pascal`）。类型：`_Float16`（CBMC 把 `+x` 提升为 `float`，并对每次运算舍入）、`_Float32x`、`_Float64x`、`_Float128x`、`__float80`、`__bf16`、`_Decimal32`、`_Decimal64`、`_Decimal128`，带后缀 `f16`、`f32x`、`f64x`、`w`、`df`、`dd`、`dl` 的常量，`long double`（编译出的程序用 80 位 x87，CBMC 用 IEEE binary128：`1.0L + 0x1p-70L == 1.0L` 只在编译出的程序中成立）连同它的 `L` 常量，`_Complex` 与虚数常量（对齐与乘积不同），以及系统头文件用这种类型声明的名称和带这种类型的内建函数（`f32xsqrtf64`、`fabsl`、`strtold`、`conj`、`__builtin_fabsl`）。`long double` 的 `sizeof`、`_Alignof`、`_Alignas` 与 `max_align_t` 两边一致，仍可使用，`DBL_MAX`、`DBL_MIN`、`DBL_EPSILON`、`DBL_TRUE_MIN` 也一样。类型选择：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type`，以及 `__auto_type`（`__auto_type s = "abc";` 对 clang 是指针，对 CBMC 是数组；用到它的 `<stdatomic.h>` 原子宏不在此报告，但 clang 的头文件写法不同，因此“程序文本（CBMC）”一行会拒绝它们）。说明工具能算出什么的内建函数，在受保护头文件与 harness 中查找（可编辑代码由完整性关卡的另一条规则拒绝）：`__builtin_constant_p`、`__builtin_object_size`。CBMC 忽略的属性：`mode`（任何写法都拒绝，虽然 CBMC 会采用 `mode(__DI__)` 之类的写法）、`cleanup`、`ext_vector_type`、`address_space`、`matrix_type`、`ms_struct`。`__PRETTY_FUNCTION__`（对 clang 是整个签名，对 CBMC 只是函数名），唯一例外是作为 glibc `__assert_fail` 的最后一个参数，`assert` 会放在那里。属性中圆括号不配对的字符串或字符字面量：CBMC 跳过属性时连引号内的括号也计数，所以 `annotate("))); return 3; ...")` 对 CBMC 是代码。在可编辑代码中（包括宏展开之后），每一项都是 `TOOL_DIVERGENCE`（`integrity` 失败，修复循环可以改写代码）。在受保护头文件或 harness 中，则在 `cbmc --preprocess` 输出的文本中查找：`cbmc` 关卡为 `INCONCLUSIVE`（反例仍会报告；`details.front_end_words` 与 `front-end-word` 诊断给出文件与行），`inductive` 关卡对其 harness 为 `ERROR`。系统头文件的文本不查找。字符串与字符字面量会跳过，但含有 `??` 或不成对引号的行除外；这种行上的属性会被报告，因为它的结尾不确定。受保护头文件或 harness 中延伸到 `#pragma` 行的属性也会被报告：CBMC 会计入该行的括号，clang 不会。检测不到：某些表达式在 `typeof` 下的类型，即两个操作数类型相同且比 `int` 窄的 `c ? a : b`（编译出的程序中是 `int`，对 CBMC 是较窄的类型）、`(x, array)`（编译出的程序中是指针，对 CBMC 是数组）以及选中数组的 `__builtin_choose_expr`（正好相反）；只有 `wp` 而没有 `cbmc` 的规格的受保护头文件中的这些词；既不改变大小也不改变调用的属性 |
| 记录布局（CBMC） | CBMC 5.95.1 对某些 struct 和 union 的布局与 clang 不同。已测得的例子：`struct { unsigned short kind; union { char name[14]; unsigned int speed; } body; }`（CBMC 为 32 字节，clang 为 20 字节）、`unsigned int` 之前的一串 `unsigned char` 位域（8 与 12 字节）、不带参数的对齐属性和 `_Alignas(类型)`（CBMC 不套用）、在空栈上的 `#pragma pack(pop)`（clang 保留紧缩设置，CBMC 取消），以及 `compile.flags` 中 CBMC 不套用的布局选项（`-fpack-struct`、`-fshort-enums`、`-mms-bitfields`）。依赖这类类型的 `sizeof`、`offsetof` 或 `_Alignof` 的代码，会按编译后的程序所没有的布局被检查。verify 运行之后，关卡对每个可编辑源文件用 clang 编译该单元（compile 关卡的选项，再加 `-g -gdwarf-5 -gno-split-dwarf -fno-debug-types-section -fstandalone-debug -fno-eliminate-unused-debug-types -fno-lto -fembed-bitcode=off`），并用 `llvm-dwarfdump --debug-info` 从目标文件的调试信息读出每个 struct 和 union；同时从预处理单元的 `cbmc --show-symbol-table` 读出同样的记录。在项目文件中声明的每个记录都必须被两个工具列出，且种类（struct 或 union）、成员名称、大小、成员偏移、成员大小、数组元素大小和位域位置相同。两个工具对某个标签各只列出一个记录时，这两个记录只按标签配对，不论声明在哪里。一个单元内同一标签有多个记录时（块作用域），每个记录按其定义所在的行配对；若该行上同标签的记录不止它一个，它就必须与 CBMC 中该标签的每个记录一致。无名记录按其定义所在的行配对：该行上两个工具各只有一个无名记录时，与该行的 CBMC 记录比较；否则，该行上两个工具各只有一个与它同种类、同成员名称的无名记录时，与那个 CBMC 记录比较。CBMC 把成员相同的无名记录合并为一个记录，位置取第一个的声明处，因此所在的行无法决定比较对象的无名记录，会与两个工具都列出的 typedef 名称所指的记录比较；没有这种名称时，若它是另一个记录的按值成员，则视为已比较（那个记录的比较涵盖它的成员）；否则它必须与 CBMC 中同种类、同成员名称的每个无名记录一致。这种配对只有在调试信息列出单元定义的每个记录时才可靠，而实际并非如此：clang 不为定义在表达式内（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、类型转换、复合字面量）、参数列表内，或它不生成代码的函数（单元从未调用的 `static` 或 `inline` 函数）内的记录写调试条目；记录位于表达式或类型转换内、或位于只在死代码中被调用（`if (0) helper();`）的 `static` 函数内时，CBMC 会列出它，于是同标签的另一个记录、或同一行上成员名称相同的另一个记录，会被拿来代替它比较。因此关卡用 clang 再编译该单元一次，选项相同、另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`，打印 clang 完成定义的每个记录，并要求该清单与第一次编译的调试信息一对一列出相同的记录。清单出自独立的一次编译，是因为这两个选项会改变 clang 编译出的布局：带上它们，clang 在右大括号处就为记录布局，写在大括号之后的属性尚未生效（已测得：`struct { char c; int i; } __attribute__((packed))` 不带这两个选项为 5 字节，带上为 8 字节），所以清单只读名称、种类与行号，不读大小。对齐用探针结构（`struct { char lead; T member; }`）比较：在 `#pragma pack()` 之后把它们附加到两个工具的预处理文本末尾；项目文件在文件作用域声明的每个 struct、union、enum 标签和每个完整对象类型的 typedef 各有一个，名称出现在项目文本中的每个系统 struct 或 union 也各有一个。两个工具都列出的系统记录同样比较；只有一个工具列出的系统记录则忽略（clang 与 CBMC 读取的编译器自带头文件不同：`<stdatomic.h>` 只对 clang 声明 `struct atomic_flag`）。系统类型只有在项目文本写出其名称时才有对齐探针：`<pthread.h>` 的 `__pthread_unwind_buf_t` 在 clang 中对齐为 16、在 CBMC 中为 8，因此写出该名称的程序为 `ERROR`，只包含 `<pthread.h>` 的程序则不是。每个差异都是一条 `record-layout` 诊断。这个步骤只会拿掉“通过”：关卡原本会通过时改为 `ERROR`（`TOOL_ERROR`），摘要即布局问题。同一次运行中 CBMC 找到的反例照常报告（`COUNTEREXAMPLE_FOUND`），因其他原因为 `INCONCLUSIVE` 的运行仍为 `INCONCLUSIVE`；此时布局问题记在 `details["record_layout_problem"]`、一条备注以及（有差异时）诊断中。布局有差异时，CBMC 是按它自己的布局算出该反例的，编译出的程序中未必会发生，与没有本步骤时相同。同样以 `ERROR` 取代通过：clang 的记录布局清单与其调试信息列出的记录不相同的单元（定义在表达式内的 struct 或 union：`sizeof(struct { int a; char b; })`、`offsetof(struct { char c; long d; }, d)`、`&(struct { int x; int y; }){1, 2}`，或编译期断言宏的 `sizeof(struct { int : -!!(e); })`；定义在参数列表内的；定义在单元从未调用的 `static` 或 `inline` 函数内的，例如函数体含有 `union { float f; unsigned u; } pun;` 而未被使用的 `static inline` 辅助函数；系统头文件也算：clang 的 intrinsics 头文件在 `static inline` 辅助函数内定义 `struct __loadu_pd` 这类记录，因此包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的单元无法通过（已测得：调用 `_mm_add_epi32` 的单元没有本步骤时通过关卡，有本步骤时为 `ERROR`），而包含 `<immintrin.h>` 的单元虽有同样的记录，有无本步骤都是 `INCONCLUSIVE`，因为 CBMC 把该头文件的辅助函数所调用的 `__builtin_ia32_*` 函数报告为未声明；测过的 35 个 C 与 POSIX 头文件没有这种记录；clang 的清单不说明某个记录为何没有调试条目，所以关卡无法把这些诚实的情况与 CBMC 会列出的情况分开；对别处定义的记录使用复合字面量或类型转换不受影响；还有 `-fblocks` 下的块指针类型，clang 会为它列出自己生成的描述记录；这种程序原本就是 `INCONCLUSIVE`（关卡为检查隐式 `int` 而运行的 `gcc -fsyntax-only` 不接受块语法，给出 `implicit-int-unchecked` 诊断），现在仍是 `INCONCLUSIVE`）、列出记录的那次编译失败而普通编译成功的单元（常量表达式依赖写在右大括号之后的属性：`struct wire { char kind; int length; } __attribute__((packed)); _Static_assert(sizeof(struct wire) == 5, "");` 在列出记录的编译中失败，因为该记录在那里是 8 字节；把属性写在标签之前（`struct __attribute__((packed)) wire { ... }`）或使用 `#pragma pack` 则没有这个影响）、预处理后的文本写出 `__va_list_tag` 或 `__NSConstantString_tag` 的单元（这是 clang 自己声明的两个记录的标签；清单无法分辨程序以这种标签定义的记录与 clang 自己的记录，没有这条拒绝时，类型转换内这样的记录会通过关卡；`<stdarg.h>` 与 `va_list` 不会写出这两个标签）、只有一个工具列出的项目记录（未使用的局部 struct、无名 struct 类型的未使用静态对象）、本步骤无法归属到单一 CBMC 记录的记录（一个单元内同一标签有两个记录，而其中一个的标签写在关键字的下一行：CBMC 报告关键字所在的行，clang 报告标签所在的行；没有 typedef 名称、也不是按值成员的无名记录，它与另一个同种类、同成员名称的无名记录同在一行，或该行没有这样的 CBMC 记录，而且有另一种布局的无名记录与它成员名称相同：例如在一张 `double value` 的查找表旁边的第三张 `static const struct { const char *name; int value; } t[]`，或 `<stdlib.h>` 之后的 `struct { int quot; int rem; }`，因为 `div_t` 和 `ldiv_t` 的成员名称相同，或宏在同一行为几个大小不同的类型 `T` 展开出的 `static struct { T value; int set; } name;`）、项目文件中探针无法拼写的类型名称（含有字母、数字、下划线以外的字符：`w$cell`）或 CBMC 所分析的文本中没有的类型名称、调试信息中的 `_Atomic` struct、union 或复数类型（作为成员、typedef、程序使用的对象或指针目标：clang 会把这类类型填充并对齐到无锁大小，3 字节的 struct 变成 4 字节，CBMC 不会，而调试信息不记载填充后的大小；两个工具布局相同的 `_Atomic struct { int a; }` 同样被拒绝）、`compile.flags` 中的 `-emit-llvm`（目标文件成为没有调试信息节的 LLVM bitcode；`-flto` 和 `-fembed-bitcode` 只在这次编译中被关闭）、会改写调试信息中名称的 `compile.flags`（`-fdebug-prefix-map=`、`-ffile-prefix-map=`、`-fdebug-compilation-dir=`、`-ffile-compilation-dir=`、`-gcodeview`）、clang 预处理文本中不符合「行号、可选的双引号文件名（不含控制字符，转义只能是 `\\` 和 `\"`）、标志数字」形状的行标记、本步骤无法归属的调试信息（编译目录不是本次运行的快照、单元以另一个文件命名、记录位于没有任何行标记提到的文件、编译预处理文本所得的记录与编译源文件所得的不同、读取器无法完整读懂的输出或布局清单（记录清单在某个条目中间结束，或缺少 clang 在每个 x86-64 单元中自己声明的两个记录之一）、目标文件不是 64 位 x86-64 ELF（`llvm-dwarfdump` 必须打印出 `file format elf64-x86-64` 与 8 字节的地址；`-m32` 与 `-m16` 产生 `elf32-i386`，而 CBMC 以 64 位目标建模；这项判断不使用记录清单，因为源代码中的字符串可以在清单里多写出一个条目）、没有目标文件）、CBMC 在探针文本上运行失败（例如项目文本写出只有 clang 的头文件才补全的类型），以及缺少 `llvm-dwarfdump`、其 LLVM 主版本与 clang 不同或读不出 clang 的版本（用 `LEANC_LLVM_DWARFDUMP` 指定该程序）。本步骤的某次工具运行超过关卡的时间限制时，以 `TIMEOUT`（而不是 `ERROR`）取代通过。本步骤不比较：harness 单元；对变量要求的对齐（对象的 `__alignof__`）；块作用域记录以及没有 typedef 名称的无名记录的对齐（其大小与成员会比较）；在项目文件中没有文件作用域名称的类型（`va_list`、向量类型，以及只出现在表达式内、只出现在程序仅测量其大小的对象中、或只作为单元声明但从未定义的函数的返回类型（`sizeof(mk())`）的 `_Atomic` struct 类型）；被某个 `compile.flags` 条目改变大小、且没有任何被比较的记录或 typedef 带有的类型（这样的条目由 `compile.flags` 检查拒绝）；受保护头文件只对 CBMC 声明、且与另一个记录同在一行的记录（配对假设两个工具读到相同的声明；上面的程序文本比较会拒绝这样的单元）；大小、偏移和对齐以外的任何差异。凡是程序文本写出这些类型的大小或对齐之处，由下一行比较。`wp` 和 `lean` 关卡没有这项检查，且这项比较只在 Linux x86-64 上测量过 |
| 大小常量（CBMC） | 关卡原本会通过时，比较每个可编辑源文件与 harness 中，项目文件各行上每个 `sizeof`、`_Alignof`、`__alignof__` 与 `offsetof` 的值。clang 从它读到的文本（见上面的“程序文本”）计算这些值；接着 clang 与 CBMC 都必须接受各自文本的一份副本，其中每个这样的表达式都与它的值核对，CBMC 拿到的是 verify 运行所读的文本。CBMC 算出不同的常量时为 `ERROR`（`TOOL_ERROR`，`constant-agreement` 诊断），消息写出该表达式、所在行与两个值：`sizeof(va_list)` 在 clang 中为 24、在 CBMC 中为 8。即使该值没有害处，程序仍被拒绝。除 `sizeof(va_list)` 外已测得：向量类型的 `_Alignof`、clang 会填充的 `_Atomic` struct 的 `sizeof`、操作数为 `char` 或 `short` 的 `sizeof(c ? a : b)`、`x` 不是常量时 Linux 内核 `__is_constexpr(x)` 中的 `sizeof`、函数的 `sizeof` 或 `__alignof__`、packed 成员或 CBMC 不套用其对齐属性之变量的 `__alignof__`、使用 `-fshort-wchar` 时的 `sizeof(wchar_t)`。同为 `ERROR`：clang 算不出常量的表达式（harness 中变长数组的大小，或 harness 中 `n` 为变量的 `offsetof(struct m, d[n])`）、只有 clang 能折叠其下标的 `offsetof`（`const` 变量），以及含有这类表达式的单元中以 `leanc_constant` 开头的项目名称、或定义了枚举常量的 `assert` 条件（glibc 把条件写两次）。可编辑源文件中下标为变量的 `offsetof` 不在此比较，列在 `details.constants`；其类型已由记录布局步骤（上一行）比较。出于其他原因的判定（反例、无法下结论的原因）都不经过本步骤，没有写出这类表达式的单元不需要额外运行。不比较：没有以这些词写出的大小（`va_list` 数组两个元素之间的距离：这样的程序仍可能是 `VERIFIED_BOUNDED`）、系统头文件各行上的表达式、位于 CBMC 忽略之处的表达式，例如成员、typedef 或变量上的 `aligned(...)` 参数、`_Generic` 未选中的分支、范围指示符的末端（CBMC 只把 `[0 ... 7] = v` 套用到元素 0：用到其余元素的程序仍可能是 `VERIFIED_BOUNDED`），以及 `inductive` 关卡的 harness |
| 枚举操作数（CBMC） | CBMC 5.95.1 把每个枚举操作数都当作 `int` 计算；没有负的枚举常量时，clang 与 gcc 使用 `unsigned int`。因此对第一个枚举常量，`mode - 1 >= 0` 在构建中为真，在 CBMC 中原本为假。如果一个枚举常量排在放不进 `int` 的枚举常量之后，CBMC 给它的类型也与 clang 不同（`enum { ALL = 0xFFFFFFFF, FIRST = 1 }`：`0 - FIRST < 0` 在 CBMC 中原本为假）。当一个单元（可编辑源文件、harness、inductive harness）的文本含有 CBMC 可能读法不同的枚举时，Lean C 读取 clang 对该文本的语法树，在每个枚举操作数和这类枚举常量的每次使用外加上到构建所用整数类型的转换。CBMC 读取转换后的副本（`build/cbmc/verify_converted/`、`build/cbmc/vacuity_converted/`）。用 clang 未优化的代码做两次比较来检查副本：它必须与原文本产生相同的代码；把每个枚举类型都改为有符号后，代码也必须相同。无法证明时关卡不能通过（`ERROR` 并带 `enum-operands` 诊断，或 `TIMEOUT`）；反例仍会报告。记录布局、枚举、`compile.flags` 条目与大小常量同时使一次运行不能通过时，摘要会逐一列出。以下情况会被拒绝：枚举类型有一个 `int` 与 `unsigned int` 都放不下的枚举常量；枚举类型写明了底层类型（`enum e : unsigned`）；两个同名（tag 相同）的枚举类型符号或大小不同；`-fshort-enums` 且使用了任何枚举类型；符号会影响结果的枚举操作数出现在 `typeof`、`_Generic`、数组大小、内建函数或内联汇编中（请在该处转换为 `unsigned int`）；对 `register` 枚举对象或与 `int` 等宽的枚举位域使用 `<<=`、`>>=`，或使用以其他宽度计算的复合赋值，例如 `+= 1L`（请写 `x = x >> 1`）；排在放不进 `int` 的枚举常量之后的枚举常量被用作数组大小或指定初始化的下标，或它的名称还指别的东西（请先声明放得进 `int` 的枚举常量）；以及 clang 无法编译的文本。可选检查看到的是构建的运算：`mode` 可以为 0 时 `unsigned-overflow` 会报告 `mode - 1`，`a` 可以小于 `b` 时会报告 `a - b`；`conversion` 会报告 `flags & ~FLAG`，因为 `~FLAG` 是负数；这与 `unsigned int` 操作数的情况相同。请写 `(int)mode - 1`、`(int)a - (int)b` 和 `flags & ~(unsigned)FLAG`。对于转换为枚举类型的值，CBMC 没有 `conversion` 检查。没有枚举类型的单元不会启动额外的编译器，只定义小常量的枚举也不会 |
| 预定义宏 | 仅适用于含 `cbmc` 或 `wp` 的规格。把 clang 在编译关卡选项（`-std`、`compile.flags`、`compile.defines`）下的预定义宏，与 gcc 在各验证器自身预处理方式下的预定义宏比较。CBMC：`-D__CPROVER__ -m64`、`-funsigned-char`、`-std=gnuNN`、它收到的 `-D` 定义，然后是它的 x86-64 定义（`__LP64__`、`__x86_64__` 等），顺序与 CBMC 调用 gcc 时相同。Frama-C：`-undef -nostdinc` 加 machdep 的内建宏（`frama-c -print-machdep-builtin-macros`，其中定义了 `unix` 与 `linux`）、`-D__FRAMAC__ -std=c11` 与 `compile.defines`。可编辑代码中用到取值不同的宏即为 `TOOL_DIVERGENCE`。需要 `gcc`，`wp` 还需要 `frama-c`；缺少时完整性关卡为 `ERROR` |
| `compile.flags` | 每一项都是一个选项，值直接接在选项后面（`-Iinclude`、`-DNAME=1`、`-std=c17`、`-includepre.h`）。规格验证拒绝输入文件、`-` 与 `--`。完整性关卡会询问 clang（`clang -### <项>`）某一项是否把下一项当作自己的值（`-I -Wno-such-dir`、`-iprefix -funsigned-char`）；这样的项得 `TOOL_ERROR`，因为 CBMC 转换与栈检查把每一项都当作独立选项读取。另外拒绝：`-fsanitize*` / `-fno-sanitize*`（sanitizer 由 `tests.sanitizers` 决定），以及把参数交给内部工具或替换工具链的选项：`-X...`（`-Xclang`、`-Xanalyzer`、`-Xlinker` 等）、`--for-linker`、`-mllvm`、`-Wp,` / `-Wa,` / `-Wl,`、`--analyze...`、`@file`、`--config`、`-fplugin` / `-fpass-plugin`、`-ccc-*`、`-B` / `--prefix`、`--ld-path` / `-fuse-ld=<path>`、`-resource-dir` / `--resource-dir`、`--sysroot` / `-isysroot`、`-ivfsoverlay` / `-vfsoverlay`、`--gcc-toolchain` / `--gcc-install-dir`、`-nostdlib` / `--no-standard-libraries` / `-nodefaultlibs` / `-nostartfiles`、`--driver-mode`。改变预处理器输出或在生成代码之前就停止的选项也会被拒绝，因为完整性关卡以 `compile.flags` 读取预处理后的源码：`-E`、`-P` / `--no-line-commands`、`-C` / `-CC`、`-d*`（`-dM`、`-dD` 等）、`-M` / `-MM`、`-fdirectives-only`、`-frewrite-includes`、`-fuse-line-directives`、`-fkeep-system-includes`、`-fminimize-whitespace`、`-traditional-cpp`、`-fsyntax-only`、`-fdriver-only`；预处理输出中没有该文件的 linemarker 时为 `ERROR`。改变 C 源码分词方式的选项也会被拒绝，因为 CBMC 以 gcc 的 gnu 模式（最高 gnu11）预处理，Frama-C 以 gcc 的 `-std=c11` 预处理：strict C89/C90（`-std=c89`、`-std=c90`、`-std=iso9899:1990`、`-std=iso9899:199409`、`-ansi`，它们没有 `//` 注释）、C23（`-std=c23`、`-std=c2x`、`-std=gnu23`、`-std=gnu2x`，它们有数字分隔符），以及 `-fdigraphs` / `-fno-digraphs`。`-Wwrite-strings` 会被拒绝：clang 把它转成 `-fconst-strings`，让字符串字面量的类型变成 `const char[N]`，而没有任何验证器套用这一点。静态分析收到其余参数。CBMC 会收到 `-D`、`-I`、`-std=` / `--std=` 与 `-funsigned-char`（有符号 `char` 是 CBMC 在 x86 上的默认），GCC 的长拼法（`--define-macro=`、`--undefine-macro=`、`--include-directory=`、`--unsigned-char`、`--signed-char`）也一样，但绝不会收到 `NDEBUG`。`-U` 只能取消它之前的 `-D`（函数式宏也一样）；其他 `-U` 会被列为未套用。警告与 `-g` 参数没有语义影响，但 `-Wdeprecated` / `-Wno-deprecated` 除外：它们在 C++ 中决定 `__DEPRECATED`，因此会保留给栈检查。其余参数列在假设“compile.flags not applied by CBMC”中，而且只有证明它们不改变 CBMC 所检查的程序时，`cbmc` 关卡才会通过。至多改变预定义宏的选项（`-O2`、`-fPIC`、加固、链接）：有无这些选项时 `clang -E` 输出的项目代码行必须相同，并且在有优化级别时项目代码行不得使用 `__builtin_constant_p`、`__builtin_object_size` 或放宽浮点运算的 pragma（`float_control`、`clang fp reassociate`）。影响会出现在 clang 未优化 LLVM IR 中的选项（`-march=`、`-mavx2`、`-ffreestanding`、`-fshort-enums`、`-mlong-double-64`、`-fmacro-prefix-map=`、`-isystem`、`-U` 等）：有无这些选项时每个可编辑单元的 IR 必须相同；它们启用 FMA 指令时，IR 中也不得有 clang 可以融合的乘加（`-ffp-contract=off`）。其他选项（`-ffast-math`、`-Ofast`、`-ffp-contract=fast`、`-fshort-wchar`、`-fcommon`、`-L`、`-T`、Lean C 不认识的选项）一律拒绝。被拒绝的选项使原本通过的 `cbmc` 关卡改为 `INCONCLUSIVE`（`UNKNOWN`），并在摘要中指明；反例仍会报告。最后一类与强制包含只看规格就能判定：`spec approve` 与 `spec review` 会警告，`inductive` 关卡在构建前停止，`run` 与 `repair` 不调用任何 provider。其他类别中，如果第一次验证已经拒绝某个选项，`run` 与 `repair` 也不会为修复调用 provider：除非修复后的代码不再依赖该选项，否则同样无法通过验证。强制包含（`-include`、`--include=`、`-include-pch`、`-imacros`、`--imacros`，列在 `details.compile_flags.forced_includes`）插入的文本由 clang 编译而 CBMC 从未看到，因此同样使原本通过的 `cbmc` 或 `inductive` 关卡改为 `INCONCLUSIVE`。对 WP 而言，每一项要么被套用，要么没有语义影响（警告与 `-g` 参数，同上），要么未被套用。只有当构建的 `char` 符号性与 Frama-C machdep 的相同（`x86_64` 上为有符号）时，char 符号性才算被套用。构建的符号性取最后一个 char 符号性参数（`-fsigned-char`、`-fno-unsigned-char`、`--signed-char` 为有符号），否则取 `clang <compile.flags> -dumpmachine` 输出的构建目标的默认值：架构 `x86_64`、`i386`、`x32`（CBMC 使用的同一张表）为有符号，其他架构视为未知是否有符号。没有 char 参数时，未知是否有符号的目标（如 `aarch64-unknown-linux-gnu`）会加入未套用项 `(default char of build target ...)`；查询失败或无法解析的三元组无论参数如何都会加入 `(build target unknown: ...)`。最后一个 `-std=` / `--std=` 选择 C11 或 C17（`c11`、`c1x`、`iso9899:2011`、`c17`、`c18`、`iso9899:2017`、`iso9899:2018`）时该参数被套用；它与 `language.standard` 一样以“Frama-C preprocesses and parses the code as c11”披露。`gnu*` 与其他标准不被套用。其余各项都未被套用，包括 `-D`、`-U` 与 `-I`（Frama-C 只收到 `sources.include_dirs` 与 `compile.defines`）。未被套用的项列在“compile.flags not applied by Frama-C”中（`wp` 阶段的 `details.compile_flags`）。只要有其中任何一项，证明就是 `wp` 关卡的 `INCONCLUSIVE`（`UNKNOWN`），绝不是 `PROVED`，而 Frama-C 模型下的结果保留在 `details.frama_c_model_verdict` 中。此时不会尝试证明修复 |
| 无函数体的函数（CBMC） | 允许：`nondet_*`、`__CPROVER*`、`__builtin_prefetch`、`__builtin_expect`。其他无函数体的被调函数会使 `cbmc` 无法通过：`<immintrin.h>` 背后的 SIMD builtin，以及完整性关卡允许、但 CBMC 没有模型的 `memchr`、`strnlen`、`strstr`、`fputc`、`putc`。路径中对名为 `return_value_<f>` 的变量（`f` 为这类函数；CBMC 存放调用返回值的临时变量，程序中同名的变量也算）有赋值的违规是 `unmodelled-callee` 诊断，不是反例，不论失败的检查是否依赖该值。这条规则看的是路径而不是数据流：以 CBMC 5.95.1 实测的写法中，只有丢弃返回值的调用（`f();`）和把调用赋给与函数返回类型相同的普通变量（`x = f();`）不写入该临时变量，单靠这样的调用不会使违规变成诊断；声明时初始化（`int a = f();`）、带类型转换的赋值、赋给成员、数组元素或经指针赋值、用于表达式、作为实参以及 `return f();` 都会写入。CBMC 自己针对这类函数报告的 `<caller>.no-body.<callee>` 属性违规也是同一诊断。其他违规仍是反例。没有反例时关卡为 `INCONCLUSIVE`（状态 `UNKNOWN`）：把调用改写成普通 C 才能得到判定 |
| 未声明的函数（CBMC） | CBMC 把对未声明函数的调用视为返回 `int`，因此未声明的 `nondet_*` 输入只会取到转换成调用方类型的 `int` 值。`function 'f' is not declared` 警告是 `undeclared-function` 诊断，会使 `cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`）；违规仍是反例（上一行“无函数体的函数”列为诊断的除外：未声明的函数若没有函数体，同样适用上一行）。`leanc.h` 声明了 `nondet_int`、`nondet_uint`、`nondet_long`、`nondet_ulong`、`nondet_llong`、`nondet_size_t`、`nondet_char`、`nondet_uchar`、`nondet_short`、`nondet_bool`、`nondet_int32_t`、`nondet_uint32_t`、`nondet_int64_t`、`nondet_uint64_t`：其他 `nondet_*` 请在 harness 中以明确的返回类型声明（例如 `unsigned long long nondet_ulonglong(void);`） |
| 隐式 int 声明（CBMC） | CBMC 5.95.1 会默默接受没有类型说明符的声明（`extern nondet_wide();`、`static nondet_b();`、局部的 `const e = ...`、没有类型的 K&R 形参），并把它当作 `int`，因此这样的输入只涵盖 `int` 的值。`cbmc` 关卡对每个预处理后的单元（包括可编辑代码）运行 `gcc -fsyntax-only -Wimplicit-int -Wmissing-parameter-type`（使用 CBMC 预处理时的 gcc 标准）。每条带 `[-Wimplicit-int]` 或 `[-Wmissing-parameter-type]` 标记的诊断都是 `implicit-int` 诊断（列在 `details.implicit_int`），会使 `cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`）；违规仍是反例（“无函数体的函数”一行列为诊断的除外）。诊断 pragma 和系统头文件标记不能隐藏它。gcc 遇到语法错误会跳过其后的内容，因此被验证程序中任何带源码位置的 gcc `error:` 同样使 `cbmc` 无法通过：它是 `implicit-int-unchecked` 诊断，列在 `details.implicit_int_check.gcc_errors`。因此以下情况按设计为 `UNKNOWN`：harness 使用 gcc 不接受的 CBMC 专用语法（`__CPROVER_bool`、量词、函数契约或循环契约）、没有类型的 `_Alignas(T)`，以及 `-std=gnu89`/`-std=gnu90` 规格的代码或 harness 使用 gcc 的 gnu89 模式不接受的 C99 构造（如模板 harness 用到的 `for (size_t i = 0; ...)`，或 `restrict`）或隐式 int。gcc 缺失、崩溃，或失败时没有带源码位置的错误，为 `TOOL_ERROR`；gcc 超时为 `TIMEOUT`。`inductive` 关卡对 inductive harness 的两份预处理文本（有无 `-DLEANC_VACUITY_CHECK`）运行同样的 gcc 检查，而且是在 Lean C 向其中插入任何内容之前；在那里，带标记的诊断或带源码位置的 gcc `error:` 都是 `ERROR`（`TOOL_ERROR`），所以 inductive harness 同样不能使用 gcc 不接受的 CBMC 专用语法。两个关卡中，只要 CBMC 构建把 `char` 当作无符号，gcc 就会收到 `-funsigned-char`，因此关于 `char` 的 `_Static_assert` 在两个工具中读法相同。只报告 gcc 带标记的行：只写形参名称而没有类型的原型（`long f(x);`）只得到不带标记的 gcc 警告，不会被报告。合法的显式 `int nondet_x(void);` 仍只涵盖 `int` 的值：harness 即规格 |
| 会赋值的 harness 条件 | `assert(rc = E)` 与 `LEANC_ASSUME(n = 8)` 会改写对象而不是比较它：`E` 非零时断言永远不会失败，而假设把 `n` 固定为 8。harness 或任何不可编辑的头文件中出现这种条件时，`cbmc` 无法通过（`INCONCLUSIVE`，状态 `UNKNOWN`，原因代码 `harness_condition_assigns`；反例照常报告），在 inductive harness 中则是 `ERROR`。来源：上一行那次 gcc 运行的 `-Wparentheses`（任何直接当作真值使用的赋值：`assert`、不加括号就传递参数的宏、`if`、`while`、`for`）、CBMC 自己的警告，以及预处理文本中最外层运算符是 `=` 或复合赋值的 `LEANC_ASSUME`、`__VERIFIER_assume`、`__CPROVER_assert`、`__CPROVER_precondition` 与 `__CPROVER_postcondition`。赋值转换为 `_Bool` 时 gcc 给出同一个警告，因此以下语句虽然不是条件也会被拒绝：`n` 为整数时的 `flag = n = 0` 与 `_Bool ok = n = 1`、返回 `_Bool` 的函数中的 `return g = v;`、参数为 `_Bool` 时的 `need(n = 0)`。有意的赋值只要自成一条语句，或显式比较其值，就能通过：`LEANC_ASSUME((x = nondet_int()) > 0)`、`assert((p = next(it)) != NULL)`、`flag = (n = 0) != 0`。不检测：自带括号的 `assert((rc = E))`、给参数加括号或取反的检查宏（`assert((c) && "msg")`、`if (!(c))`）、赋值外面的类型转换或逗号运算符、`assert(rc \|= 1)`、位于条件更内层的赋值（`n == 8 && (n = 8)`）、`++` 与 `--`、参数不是 `_Bool` 的 helper 函数（`void check(int ok)` 与 `check(rc = E)`）、会写入的 helper 函数、`__builtin_choose_expr` 之内对枚举对象的赋值、`assert`、`if`、`while` 或 `for` 中对 `_Atomic` 对象的赋值、名称带括号的内建函数（`(__VERIFIER_assume)(n = 4)`；此时报告会写明假设未列出） |
| `#pragma CPROVER`（CBMC） | 不论 `#pragma CPROVER check push` 及其后的 `#pragma CPROVER check disable "bounds"` 出现在单元的什么位置，CBMC 5.95.1 都会执行（前面没有 push 的 disable 会让它崩溃）：受保护头文件中、harness 中、一行里其他记号之后，甚至在它忽略的属性内的两个引号之间。此后的代码就不再做所指名的检查。`cbmc` 关卡在任何 CBMC 运行之前，在 `cbmc --preprocess` 为每个单元（每个可编辑源文件和 harness，包括 vacuity 文本）输出的文本中查找连续的 `#`、`pragma`、`CPROVER`（之间只允许 CBMC 接受的空白）。命中即为 `cprover-pragma` 诊断，`cbmc` 为 `ERROR`（`TOOL_ERROR`）。查找不跳过字符串字面量，所以拼出该 pragma 的字面量也会被拒绝；harness 也不能为自己的代码使用该 pragma：harness 包含可编辑文件时，CBMC 可能保留 harness 那份函数副本。`leanc spec review` 和 `spec approve` 以同样方式读取 harness，所以带有该 pragma 的 harness 会显示为 `NOT READ` |
| CBMC 预处理选项（CBMC） | `cbmc --preprocess` 会把它的选项（`-I`、`-D`、源文件路径）交给 shell 命令行，所以其中某些字符可以改变该命令，使 CBMC 检查的文本与 clang 编译的不同。`cbmc` 与 `inductive` 关卡每次运行 `cbmc --preprocess` 之前，每个参数都只能由字母与数字（任何文字系统，含其组合符号）、`_ @ % + = : , . / - ~` 和空格字符（不含 tab 与换行）组成，且不能以 `~` 或空格开头。这涵盖 `compile.defines`、`compile.flags` 中的 `-D` 与 `-I`、`sources.include_dirs`、源文件与 harness 的路径，以及 Lean C 自己的 include 目录。出现其他字符时不对该单元运行 CBMC，该关卡为 `ERROR`（`TOOL_ERROR`）；`cbmc` 关卡另给 `cbmc-shell-text` 诊断，`inductive` 关卡只在摘要中指出该参数（只有 inductive harness 的路径含有这种字符时，拒绝的是 `inductive` 关卡），`leanc spec review` 和 `spec approve` 则把 harness 显示为 `NOT READ`。代价：`LIMIT=(4 * 2)`、`AREA=2*3`、`SQUARE(x)=((x) * (x))` 这类值，虽然 CBMC 目前读得正确，也会被拒绝；请写成 `LIMIT=8`，或在受保护头文件中 `#define` 该宏；路径则请重命名文件或目录，若是 Lean C 自己的路径则请移动 Lean C |
| CBMC 内部错误 | 不变式违规报告为 `TOOL_ERROR`（“CBMC internal error”），并附带 File/Condition/Reason 摘录，而不是内存不足提示 |
| 契约安全检查 | `contract.safety` 中的检查会加入 CBMC 的属性检查；规格哈希不变 |
| sanitizer 构建 | 测试、所有权追踪和 Lean 向量的构建都在 `compile.flags` 之后加上 `-fno-builtin -fno-optimize-sibling-calls`，这样 clang `-O1` 无法删除未使用的分配（`malloc`、`strdup`、`aligned_alloc`、C++ `new`），也无法删除包装函数的栈帧 |
| 内存检查的局限 | `limitations` 列出泄漏检查看不到的部分；只有关卡得出判定（`PASS` 或 `FAIL`）的检查才算数。LeakSanitizer 只报告不可达的块。没有 CBMC `memory-leak` 判定时，只在测试路径上检查泄漏。CBMC 不检查对齐、严格别名、`restrict`，也不检查同一分配内子对象之间的溢出 |
| `inductive` 关卡（opt-in） | 在 `cbmc` 之后运行，前提是规格的 `gates` 列出 `inductive`；此时规格验证器要求有 `inductive` 段落、`cbmc` 关卡以及 `verification.malloc_may_fail: false`。与 `cbmc`、`wp`、`lean` 一样，它只在完整性关卡通过、并且受保护文件再次与批准比对之后运行。它需要 `cbmc`、`goto-cc` 与 `goto-instrument`（`LEANC_CBMC`、`LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT`），三者的版本行都恰好有一个 `(cbmc-X.Y.Z)` 标记，且都是同一个经过测试的版本（只有 5.95.1），`goto-cc` 必须以 gcc 身份运行（`gcc (goto-cc ...`）；否则为 `ERROR`。该关卡的每次工具运行（预处理、goto-cc、goto-instrument、两次 CBMC 运行以及其间的性质列表）都受 `verification.timeout_s` × `--timeout-scale` 与 `verification.memory_mb` 限制；超时就是 `TIMEOUT`，永远不是部分通过。目标函数必须被 claim，这可能使关卡变慢（`examples/inductive_sponge`：verify 运行约 35 秒 CPU 时间，vacuity 运行约 11 秒） |
| inductive harness | `inductive.harness` 受保护。它的 `main()`（只定义一次，且在该文件中）以 `LEANC_ASSUME` 在任意状态上假设状态不变量，直接调用 claimed 函数，在调用之后断言，并至少含有一个 `LEANC_REACH`。Lean C 对自己的副本插桩，以下每一项都是 `ERROR`：某条路径在 harness 的一次 claimed 调用之后又到达第二次 claimed 调用（由插入的断言逐路径检查，因此没有 claimed 函数会从另一个函数的结束状态开始）；在 claimed 调用之后出现 `LEANC_ASSUME` 或 `__VERIFIER_assume`（同一函数内静态检查，并逐路径检查），或在假设中调用 claimed 函数；出现字符串 `__VERIFIER_assume` 或 `__CPROVER_assume`（以 asm label 或 alias 属性给函数取这个名称）；claimed 函数以直接调用以外的方式使用，或从未被调用；在函数体中引用 `main`；在进入 claimed 函数之前运行了可编辑源文件中的任何函数（假设中的可编辑 predicate、setup 调用、claimed 调用的参数：每个可编辑函数都会被插入入口检查）；`main()` 中除了唯一一个位于最后的顶层 `return` 以外的 `return`，或 `main()` 中的 `goto`；`main()` 中从最后一个 `LEANC_ASSUME`（没有就从开头）到第一次 claimed 调用结束之间的 `=`、复合赋值、`++` 或 `--`，一般声明 `T x = ...;` 的 `=` 除外；harness 翻译单元或其头文件中使用 `exit`、`abort`、`_Exit`、`quick_exit`、`longjmp`、`raise`、`err`、`errx`、`verr`、`verrx` 或其他会结束或跳出路径的名称，即使只是作为函数指针值；harness 翻译单元或其头文件中任何被 gcc 标记为没有类型说明符的声明，或 gcc 无法解析的文本（隐式 int 那一行的 gcc 检查）；会赋值的条件（见该行）；harness 翻译单元或其头文件中出现 CBMC 专用词表中的词（见 inductive 构建一行）；`leanc_` 名称；读取 inductive 运行会保留其初始值的可编辑对象（const，或含 const 成分）；`#include` 可编辑源文件；有无 `-DLEANC_VACUITY_CHECK` 的两次预处理结果除 `LEANC_REACH` 展开外还有差异。不检测：harness 的其他代码也会缩小被覆盖的状态（声明的初始值、最后一个 `LEANC_ASSUME` 之前的写入、第一次 claimed 调用之后的写入、包住断言的分支、helper 函数；除 `__CPROVER_assume` 外，对 CBMC 内建函数的调用不会被列为假设，而 `__CPROVER_allocated_memory(0, 4096)` 会让 CBMC 接受空指针解引用，这是在单个文件上测得的），因此批准者必须审查整个 harness |
| inductive 构建 | 该关卡只处理每个可编辑单元、harness（有无 `-DLEANC_VACUITY_CHECK` 各一次）及其复制模型的 `cbmc --preprocess` 输出（`SOURCE_DATE_EPOCH` 与有界关卡相同）；stderr 上的 `PREPROCESSING ERROR` 行、不是有效 UTF-8 的输出以及没有该单元本身 linemarker 的输出都是 `ERROR`。`inductive.contracts` 中的子句必须通过严格的文法（不允许调用、赋值、`++` / `--`、`?:`、逗号、取地址、`sizeof`、量词，也不允许 `sources.editable` 中定义的宏名或 `NULL`、`INT_MAX` 等标准宏名；见 [docs/spec-format.md](docs/spec-format.md)），只有其完全加括号的渲染结果会被插入，位置是契约所在行上写出的那一个带 `{` 循环体的 `for` / `while` 循环。其他位置，或无法编译的子句（例如受保护头文件中的宏名，在那里不会被展开），都是 `contract_rejected`（`INCONCLUSIVE`）。`goto-cc --verbosity 2` 先编译可信单元（复制模型，然后是 harness），再编译可编辑单元。链接各单元之前，Lean C 读取每个单元单独编译后的符号表：可信单元（复制模型、harness 及其包含的头文件）与可编辑单元都定义的函数或对象为 `ERROR`，其中一个定义是 `static` 时、两者来自同一头文件行时也一样，因为 goto-cc 对每个名称只保留一个定义且不输出任何消息（请给可编辑的那个改名，或不要把该定义放在双方都会编译的内容中；受保护头文件中定义、且 harness 与可编辑源文件都包含的 C99 `inline` 函数会因此被拒绝，即使可编辑源文件带有它的 `extern inline` 声明）。每个单元的符号表会先被检查：定义位置不指向任何文件的函数或对象（只有 `#line 1 "<reference>"` 这样的行指令才会把定义放在那里）为 `ERROR`，除非它是 CBMC 5.95.1 自己定义的 28 个对象之一；位于这种位置、名称带 `__CPROVER_` 前缀的形参或局部变量也是 `ERROR`，因为把名称绑定到单元的检查和拒绝声明 `__CPROVER_` 名称的检查都是按文件读取符号的。基于同样的原因，在编译任何内容之前还会检查每个可编辑单元和 harness 的预处理文本：位于名称为空、或以 `<` 或反斜杠开头的行标记之下的文本，以及任何不是位于预处理器所写的行标记、`#pragma` 或 `#ident` 行开头的 `#`，都是 `ERROR`（CBMC 5.95.1 还接受前面有空白、位于行中间、或带 `line` 字样的行标记；在这种位置重新声明内建函数，例如在 `#line 1 "<built-in-additions>"` 之后写 `void __CPROVER_havoc_slice(void *, unsigned char);`，会改变 CBMC 转换其调用实参的方式，而任何符号检查都看不到它）。该文本中的 `#pragma CPROVER` 行同样是 `ERROR`，不论它来自哪里（预处理器会把 `_Pragma` 运算符写成这样的行）：受保护头文件中的 `#pragma CPROVER check push` 加 `#pragma CPROVER check disable "bounds"` 会让 CBMC 对包含它的每个单元的其余部分关闭边界检查，而完整性关卡的 pragma 规则只读可编辑代码。在编译任何内容之前，每个可编辑单元和 harness 的预处理文本（包括头文件，不含字面量）不得含有 CBMC 5.95.1 读作关键字或不带任何消息地丢弃、而 gcc 与 clang 读作普通名称的词：`__CPROVER_` 关键字（`__CPROVER_thread_local`、`__CPROVER_bool` 等）、`__declspec`、`_declspec`、`__offsetof__`、裸的 `offsetof`、`__cdecl`、`__cdecl__`、`_cdecl`、`__stdcall`、`_stdcall`、`__fastcall`、`_fastcall`、`__thiscall`、`__vectorcall`、`__clrcall`、`__w64`、不是作为属性名称的 `__aligned` / `__aligned__`、gnu89/gnu90 规格中的 `restrict`、构建标准不是 gnu 标准的规格的可编辑单元中的 `asm` 与 `typeof`（编译器在那里读作名称，CBMC 总是读作关键字），以及任何其他没有被调用的 `__CPROVER_` 名称；出现这样的词为 `ERROR`（名为 `__CPROVER_thread_local` 的 `typedef` 会让所声明的输入在 CBMC 中变成 `int`，名为 `__w64` 的字段会从结构体中消失）。CBMC 5.95.1 以不同于 gcc 与 clang 的大小、对齐或精度处理的类型词在同样的文本中也是 `ERROR`：`__bf16`（CBMC 当作 IEEE 半精度）、`_Float32x`（4 字节而不是 8）、`_Float64x`（8 而不是 16）、`__float80`、`_Float128x`、`_Decimal32`、`_Decimal64`、`_Decimal128`，以及 `_Complex`、`__complex__`、`__complex`（CBMC 中对齐为 1，所以含有它的结构体布局不同）。按设计这也会拒绝诚实的项目：glibc 在 `_GNU_SOURCE` 下于 `<stdlib.h>`、`<math.h>` 和 `<wchar.h>` 中声明 `_Float32x` 与 `_Float64x` 函数，`<immintrin.h>` 使用 `__bf16`，`<complex.h>` 与 `<tgmath.h>` 使用 `_Complex`；这样的项目得不到 inductive 判定。harness 中的 `long double` 也是 `ERROR`，依据是“两个前端读法不同的词”一行。在链接后的符号表中，每个可信符号都必须仍绑定到它自己的定义，不得存在 `<可信名称>$link<N>` 重命名（两个 static 之间也一样：请给可编辑的那个改名），可编辑文件中的符号不得命名为 `leanc_...`，源文件中也不得声明 `__CPROVER_` 名称；否则为 `ERROR`。goto-cc 的 `function 'f' is not declared` 警告是 `undeclared_function`（`INCONCLUSIVE`）。之后运行 `goto-instrument --dfcc main --apply-loop-contracts`（从不使用 `--loop-contracts-file`，也从不省略 `--dfcc`）；harness 与 CBMC 函数库之外仍没有契约的循环是 `loop_without_contract`（`INCONCLUSIVE`），且不运行 CBMC。`memcpy`、`memmove` 与 `memset` 被替换为模型：检查来源与目的范围（`memcpy` 还检查不重叠），然后让目的内容变成任意值；非 const 的 static 对象从任意值开始；内存分配永不失败 |
| inductive 判定 | verify 运行是 `cbmc dfcc.goto --no-library <checks> --unwind U --unwinding-assertions --no-self-loops-to-assumptions [--object-bits N] --json-ui`，其中 U = max(`verification.unwind`, 最长的 assigns 列表 + 2)，且只有强制检查类别（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、`undefined-shift`）：从任意状态出发，合法的模运算与泄漏没有意义，因此 `verification.checks` 与 `contract.safety` 的类别只保留有界结果。每个契约都必须对应恰好一个 CBMC 循环，且该循环具备全部五个类别 `loop_invariant_base`、`loop_invariant_step`、`loop_decreases`、`loop_assigns`、`loop_step_unwinding`（否则为 `ERROR`）；完全没有这些性质的契约（其循环无法从 harness 到达）是 `contract_rejected`。vacuity 运行不带检查选项，也不带 `--no-self-loops-to-assumptions`，而且只判定探针：`--show-properties` 列出同一程序的性质，其中每个探针以 `--property` 选中（列表无法解析，或选中的探针没有结果，为 `ERROR`）。它必须到达每个 `LEANC_REACH` 位置、每个 claimed 函数入口的 `leanc_function:<f>` 探针、每个带契约循环体开头的 `leanc_loop:<file>:<line>` 探针，以及每次 claimed 调用之后的 `leanc_return:<f>` 探针；不可达的探针是 `vacuous_harness`。不成立的性质给出 `INCONCLUSIVE` 与原因代码：`inductive_step_failed`、`suspected_non_termination`（decreases 子句，位于该循环）、`unwind_insufficient`、`unmodelled_callee` 或 `property_unproved`。这些失败的 kind 是 `unproved`，永远不是反例，因为每次 claimed 调用与每个循环都从任意状态开始，而真实执行可能永远到不了那个状态。无法判定的性质、违反 harness 规则，或 CBMC 的性质列表中缺少 harness 断言，都是 `ERROR`。该关卡的结果是 `PASS`、`INCONCLUSIVE`、`TIMEOUT` 或 `ERROR`，永远不是 `FAIL`。必需的 `PASS` 加上 `cbmc` `PASS` 得到 `VERIFIED_INDUCTIVE`，它陈述的范围列在 `assumptions` 中 |

## 机器接口（AI agent / CI）

使用 `--json`，并按退出码或 `status` 分支。以 exit 2、70 或 130 结束时，以及在 `spec approve` 的交互确认中拒绝确认（exit 40）时，不会输出 JSON 对象，消息写到 stderr。成功的 `generate` 报告的 `status` 为 `UNKNOWN`，`exit_code` 为 0。`leanc verify SPEC --json` 的输出如下：

```json
{
  "command": "verify", "status": "COUNTEREXAMPLE_FOUND", "exit_code": 13,
  "run_id": "verify-20261121T034210Z-7c8afd", "run_dir": ".../.leanc/runs/verify-...",
  "provider": null, "report": ".../report.md", "messages": ["..."],
  "verification": {
    "status": "...", "success": false, "spec_id": "...", "spec_version": 1, "spec_hash": "...",
    "source_hashes": {"src/array_lookup.c": "<sha256>", "...": "..."},
    "approval": {"...": "..."},
    "stages": [{"stage": "cbmc", "outcome": "FAIL", "status": "...", "required": true, "invoked": ["cbmc"],
                "duration_s": 1.2, "summary": "...", "tools": ["cbmc"], "failures": 3}],
    "detected_by": ["asan", "cbmc"], "reasons": ["..."], "assumptions": ["..."], "limitations": ["..."],
    "reason_codes": [{"code": "gate_failed", "stage": "cbmc", "location": null, "detail": "..."}],
    "failures": [{
      "id": "sanitizer:index_equals_count:asan:heap-buffer-overflow", "tool": "asan", "stage": "sanitizer",
      "kind": "...", "property_id": "...", "location": {"file": "src/array_lookup.c", "line": 9, "column": 16, "function": "array_lookup"},
      "inputs": [{"name": "argv", "value": "index_equals_count", "type": null}],
      "description": "...", "raw_ref": "raw/...", "ownership_trace": null
    }]
  }
}
```

`reason_codes`（也在 `verification.json` 中，并列在 `verification.md` 与 `report.md` 的“Reason codes”下）在成功状态下为空。否则它以未通过的必需阶段解释状态（`SPEC_UNAPPROVED` 时以规格检查解释）；每一项有 `code`、`stage`、`location`（或 `null`）与 `detail`。有具体代码的 `INCONCLUSIVE` 阶段只列出具体代码；其他结果先给出通用代码（`gate_failed`、`gate_skipped`、`gate_timeout`、`tool_error`、`gate_inconclusive`）。具体代码有 `unwind_insufficient`、`vacuous_harness`、`vacuity_unchecked`、`unmodelled_callee`、`undeclared_function`、`project_text_differs`、`harness_condition_assigns`、`property_unproved` 与 `frama_c_model_only_proof`，`inductive` 关卡另有 `inductive_step_failed`、`suspected_non_termination`、`contract_rejected` 与 `loop_without_contract`；`no_formal_gate` 标记既没有 `cbmc` 关卡也没有必需 `wp` 关卡的 `UNKNOWN` 规格。请按 `status` 与 `exit_code` 分支；代码说明原因。

`source_hashes` 给出各关卡所读的每个所列文件的 SHA-256，键是相对于项目根目录的路径（修复之后是修复后的文件）；规格由 `spec_hash` 表示。`verify`、`repair` 或 `run` 报告成功之前，会把规格与每个所列文件与工作区比较（原本不存在的文件必须仍不存在）。只要有一个不同，该次运行就以 `status` `UNKNOWN`（exit 20）结束：`changed_during_run` 列出这些文件，`verification.success` 为 `false`，而 `verification.status`、`verification.exit_code`、`verification.reasons` 与 `verification.reason_codes` 保留快照的判定。使修复无法开始、无法写回，或因批准失效而提前结束的修改，也列在 `changed_during_run`；没有内容时不输出该字段。失败的结果不做比较；`--no-write` 未写回的修复后候选也不做比较，它的成功只说明该候选。比较之后的改动检测不到，因此发布源代码的步骤应自行检查，例如把输出存为 `out.json`，在项目根目录运行：

```sh
jq -r '.verification.source_hashes | to_entries[] | "\(.value)  \(.key)"' out.json | sha256sum --check --strict
```

`leanc spec review SPEC --json` 输出 `spec_id`、`version`、`spec_hash`、`changes_since_approval`（首次批准前为 `null`）、`protected_files` 与 `editable_definitions`：`{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`。`used_by` 列出使用该名称、而链接进其中的已批准文件都没有定义它的程序；`replaceable_in` 列出只以非强定义形式定义该名称的原生驱动程序，以及在 harness 文件以外的文件中定义该名称的 harness；`programs[].names` 和 `programs[].replaceable` 是每个程序的这几类名称。每个指定的程序都已读取时 `complete` 为 true。inductive harness 永远是 `"read": false`、`"tool": "not read by any tool"` 的程序，所以有 `inductive` 段的 spec 的 `"complete"` 永远是 false。列表完整或不适用（C++、既无 harness 也无原生驱动程序）时 exit 0，有已批准程序为 `NOT READ` 时 exit 30。它不向项目写入任何内容。

`leanc spec strength SPEC --json` 输出它也存为 `strength.json` 的记录：`spec_id`、`version`、`spec_hash`、`approved`、`source_hashes`、`gates`（判定关卡）、`gates_not_asked`（规格中没有参与判定的关卡）、`functions_not_judged`（每个没有任何改动版本得到判定的已编译函数的 `"file:line:name"`）、`generated`、`not_built`、`unchanged_object`、`not_started`、`stopped_by`（`max-mutants`、`time-budget` 或 `null`）与 `mutants`：`[{"file", "line", "column", "function", "operator", "before", "after", "verdict", "outcomes"}]`。`verdict` 为 `survived`、`formal-gate-passed`、`no-verdict`、`caught` 或 `refused`（被编译或完整性关卡挡下，所以没有判定）；`outcomes` 是每个运行过的关卡及其结果。

运行目录结构：

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         （修复轮次：repair/round-N/verify/）
    verification.json  verification.md
    snapshot/   实际被验证的源代码
    approved/   只含受保护文件；在此再读一次 harness 与驱动程序，结果必须相同
    raw/        工具原始输出：cbmc-verify.json、compile/、integrity/、static_analysis/（SARIF）、sanitizer/、wp/、lean/
    logs/       每次工具调用的 stdout / stderr，按执行顺序编号
    build/
```

控制台文字、`report.md`、`verification.md` 与 `leanc.log` 会把控制字符（换行与制表符除外）显示为 `\xNN`，因此取自被测代码的文字不能改写终端画面。`raw/`、`logs/` 下的文件与 JSON 输出中的值不做这种转换。

测试用例以错误的退出码结束时，该失败的 `explanation` 会引用测试程序 stderr 的最后几行。被测代码也能写入这些内容，因此它们只是提示，不是证据。

可编辑代码中某个循环的 unwinding assertion 失败，而且 CBMC trace 的最后几次迭代只执行可编辑代码（没有经过可能读取新输入的 harness 桩函数、头文件辅助函数或库函数）、写入的值也与前一次迭代完全相同时，该失败的 `explanation`、阶段摘要和 `repair` 的消息会说明这些迭代没有改变任何东西：提高界限之前先检查循环是否有进展。这是提示，不是不终止的证明；状态仍为 `UNKNOWN`，也不会自动修复该循环。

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

agent 修正代码有两种方式：

1. **外部 agent 循环。** 运行 `leanc verify SPEC --json`，读取 `verification.failures`（位置、输入、性质）与 `raw_ref`。只修改 `sources.editable` 列出的文件（规格有时还包括 `inductive.contracts` 或 `lean.proofs`），然后再验证。遇到 exit 0，或 40（需要人处理）、20/21/30（不是代码缺陷，请看 `reasons` 与 `reason_codes`；`loop_without_contract`、`contract_rejected` 与 `inductive_step_failed` 需要修改 `inductive.contracts`）时停止。带有 `changed_during_run` 的 exit 20 不必停止：`verify` 运行期间规格或所列文件被修改，请再验证一次。
2. **内置循环。** 运行 `leanc run SPEC --provider openai --json`（或 `repair`）。Lean C 会调用模型、对每个补丁做策略检查，并且只把所有必需关卡都通过的候选写回：验证通过的候选（`VERIFIED_BOUNDED` / `VERIFIED_INDUCTIVE` / `PROVED`），或者在既没有 `cbmc` 也没有 `wp` 关卡的规格中状态仍为 `UNKNOWN` 的候选（`--no-write` 不把修复后的候选写回；在 `run` 中，生成缺少的源文件或以 `--regenerate` 重新生成时仍会写入 `sources.editable`）。运行期间您对可编辑文件的修改会保留：不会以生成的代码覆盖，修复不会开始，或者已完成的候选留在该次运行的 `verified-candidate/`（只有在最后一次检查与写入之间那一刻的修改检测不到）。

修复策略会拒绝以下补丁：写入可编辑文件以外的文件、加入 `__CPROVER_*` / `LEANC_*` / `__builtin_assume`、删除 `assert`、抑制警告或 sanitizer、`#include` 逃逸、`system`/`exec`/`fork`/`socket`、inline asm、把目标函数掏空，以及过大的补丁。重复的补丁会被判定为循环。结果变成 `UNKNOWN`/`TIMEOUT` 不算改善；失败只有在它的关卡对新候选得出完整判决时才算已修复（没有运行、无法构建测试程序、出错、超时或留下未检查部分的关卡没有修复任何东西）。一旦剩余关卡的任何结果都无法让候选成为改善，这些关卡在该轮中为 `SKIPPED`。下一个 prompt 会展示最近一个被拒绝或还原的候选：它的差异、违反的策略、新的或位置不同的错误与失败，以及每个运行了却没有得出完整判决的关卡的摘要。使用 `inductive` 关卡时，契约文件必须通过子句文法（`LOOP_CONTRACT`）；在只剩证明关卡未通过、且其中包含 `inductive` 的轮次，修改其他任何文件都会在验证前被拒绝（`CONTRACTS_ONLY_ROUND`）；而当 `inductive` 关卡在修复会话开始时没有通过时，C 代码与会话开始时不同、且通过 `inductive` 关卡的候选会在验证后被拒绝（`INDUCTIVE_CODE_EDIT`）：它永远不会被接受或写回，其源文件留在 `repair/round-<n>/blocked-candidate/` 供人审查。修复衡量进展时，`inductive` 阶段的原因代码与失败一起计算。

## LLM provider

**mock**（`leanc.yaml` 没有设置 provider 时的默认值）。它从 `<project>/mock/` 读取 fixture（可用 `--mock-dir` 覆盖）：

```
mock/
  spec_draft.yaml、harness_draft.c、tests_draft.c    `spec draft` 返回的内容
  generate/<可编辑文件路径>        例如 generate/src/safe_ratio.c
  repair/round-<N>.json            {"root_cause": "...", "rationale": "...", "files": {"src/x.c": "<完整内容>"}}
                                   或以 "patch": "<unified diff>" 取代 "files"；缺少某轮 = 没有提案
```

**openai**（任何 OpenAI 兼容的 chat-completions 端点）：

| 变量 | 含义 |
|---|---|
| `LEANC_API_KEY`（或 `OPENAI_API_KEY`） | API key。日志、报告与 transcript 中都会遮蔽，也不会传给子进程。若用 `LEANC_BASE_URL` 指向本地服务器，可以留空 |
| `LEANC_MODEL` | 模型名称（必填） |
| `LEANC_BASE_URL` | 默认 `https://api.openai.com/v1` |
| `LEANC_ALLOW_INSECURE_HTTP=1` | 允许通过明文 `http://` 把 API key 发送到非 loopback 的主机。未设置时，只要设置了 key（`OPENAI_API_KEY` 也算），这样的 `LEANC_BASE_URL` 就会被拒绝；`localhost`、`*.localhost`、loopback IP 以及不带 key 的端点始终允许 |
| `LEANC_LLM_TIMEOUT` | 请求超时秒数 |
| `LEANC_LLM_MAX_RETRIES` | 暂时性错误的重试次数 |
| `LEANC_LLM_MAX_TOKENS` | 最大生成 token 数（看到 `finish_reason=length` 时请调高） |
| `LEANC_LLM_TEMPERATURE` | 数字或 `default` |
| `LEANC_LLM_JSON_MODE=1` | 发送 `response_format: json_object` |
| `LEANC_LLM_PROXY` | `env`（使用 `HTTPS_PROXY`）或 `none` |

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
leanc spec draft --id my-func --requirement "实现一个……" --provider openai   # 不受信任的草案 -> 审查 -> 批准
leanc run path/to/spec.yaml --provider openai --json
```

prompt 位于 `leanc/llm/prompts/`。对 C 规格，生成和修复 prompt 会事先列出规则：可编辑代码可以调用的库函数，以及策略检查和完整性关卡的规则，直接取自检查器自己的表（`leanc/repair/code_rules.py`）。评估模型时，请自行记录模型、温度与 prompt 版本。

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
| `LEANC_HOME` | 批准密钥与账本目录（默认 `$XDG_CONFIG_HOME/leanc`，未设置 `XDG_CONFIG_HOME` 时为 `~/.config/leanc`）；请放在工作区之外 |
| `LEANC_CLANG`、`LEANC_CLANGXX`、`LEANC_CBMC` | 工具路径 |
| `LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT` | `inductive` 关卡使用的 `goto-cc` 与 `goto-instrument`；未设置时搜索 `PATH`。它们与 `cbmc` 必须报告同一个经过测试的版本（5.95.1） |
| `LEANC_LLVM_DWARFDUMP` | 与 clang 的 LLVM 主版本相同的 `llvm-dwarfdump`（`cbmc` 关卡用它读取记录布局）；否则依次搜索 clang 真实程序所在目录、`/usr/lib/llvm-<主版本>/bin`、`/usr/bin/llvm-dwarfdump-<主版本>`，再是 `PATH` 上的 `llvm-dwarfdump-<主版本>` 和 `llvm-dwarfdump`，采用第一个与 clang 主版本相同的；都不相同时，把找到的第一个报告为版本不符 |
| `LEANC_FRAMAC` | `frama-c`（>= 27，含 WP）；未设置时搜索 `PATH` 与 `/opt/opam/*/bin` |
| `LEANC_LEAN` | `lean`（含 `leanchecker` 的 toolchain）；未设置时搜索 `PATH` 与 `/opt/lean/*/bin` |

## V2 可选工具

| 功能 | 安装 | 规格 | 对状态的影响 |
|---|---|---|---|
| Frama-C/WP + ACSL | `sudo apt-get install -y opam z3 cvc5 && opam init -y && opam install -y frama-c alt-ergo`（Ubuntu 的 `frama-c-base` 不含 WP） | ACSL 契约写在受保护头文件中，关卡 `wp` | `PROVED` 唯一的途径；证明修复让 AI 补上 loop invariant |
| Lean 4 | release toolchain 解压到 `/opt/lean/<版本>`，或使用 elan | 受保护的模型与定理陈述；证明由 AI 编写；kernel + `leanchecker`；只接受标准公理；差分测试向量 | 模型层级：未证明 → `UNKNOWN`，向量不符 → `RUNTIME_TEST_FAILED`；永远不会产生 `PROVED` |
| C++20 | `clang++`（clang-18 自带） | `language: {name: cpp, standard: c++20}` | 没有可用的 C++ model checker，因此最佳结果是 `UNKNOWN` |
| Inductive profile（opt-in，C） | 除 `cbmc` 外不需要别的：Ubuntu 24.04 的软件包就是 CBMC 5.95.1（唯一经过测试的版本），并附带 `goto-cc` 与 `goto-instrument` | 受保护的 `inductive.harness`、可编辑的 `inductive.contracts`、`inductive.functions`（含 `target.function`），关卡 `inductive` 与 `cbmc` 并列 | `cbmc` 也通过时为 `VERIFIED_INDUCTIVE`（exit 0）；永远不会产生 `PROVED`；证明无法下结论时为 `UNKNOWN`，此时修复只能改契约文件 |

`leanc doctor` 会报告上述每个工具。缺少某个工具时，相关测试会被跳过，而不是失败（缺少 `goto-cc` 或 `goto-instrument`，或者 CBMC 版本不是 5.95.1，会让使用真实工具的 inductive 测试失败，而不是跳过）。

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

全部复现：

```bash
python -m scripts.run_experiments                       # 全部示例；应报告 N/N 符合
python -m scripts.run_experiments --only array_oob div_by_zero
```

脚本会把每个示例复制到临时项目，并用临时的 `LEANC_HOME` 批准。接着通过真正的 CLI 运行 `verify` 与 `run --provider mock --regenerate`，再与 `expected.yaml` 比对结果。同一示例的 `verify` 与 `run` 互相独立，会并行执行，各用自己的 `LEANC_HOME`（`--jobs N`，默认为 CPU 数）；使用 `wp` 关卡的示例最后逐一执行，因为证明器的时间上限可能按实际经过的时间计算。SIGINT 或 SIGTERM 会停止正在运行的子进程及其工具，且不写出结果。输出写到 `experiments/results/`（本地生成，已加入 gitignore）。详见 [docs/experiments.md](docs/experiments.md)。

## 开发 Lean C

规则声明在 [`constraints.toml`](constraints.toml) 中。它的作用相当于 yarn 项目里的 constraints 文件，是唯一的规则来源。`python -m scripts.constraints` 检查这些规则，`tests/test_architecture.py` 运行的是同一个引擎。agent 指令写在 [`CLAUDE.md`](CLAUDE.md) 中，其中的分层区块由 `constraints.toml` 自动生成。

- 严格的单向分层、无环的模块图，且只允许顶层 import：
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  共享代码往下层移。包的 `__init__` 只能 re-export 自己的子模块。
- `leanc/`、`tests/`、`scripts/` 中不得有注释或 docstring，`tests/` 或 `scripts/` 下的 `fixtures/` 目录除外。意图要用名称、常量、Enum 与 frozen dataclass 表达。
- 不得有 bare/`Exception`/`BaseException` handler（唯一的例外是 `leanc/cli.py` 的 `main()` 中的 `except Exception` / `except BaseException`，它以 exit 70 结束；那里同样不允许 bare `except:`），也不得吞掉异常。
- 每个 `.py` 文件最多 600 行（`fixtures/` 目录同样除外）。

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

`python -m scripts.corpus` 把 `tests/fixtures/corpus/projects/<set>/<project>` 下的每个项目复制到临时目录，用全新的 `LEANC_HOME` 批准（`spec approve --yes`），再运行 `verify --json`。子进程以及检查 leanc 导入位置的探测进程以 `python -P -s`（不加载用户站点目录）运行，删除所有继承的 `PYTHON*` 变量，`PYTHONPATH` 只含仓库，并设 `PYTHONDONTWRITEBYTECODE=1`，因此项目中的文件、调用者的 `PYTHON*` 变量和用户站点目录都不能在子进程中替换 leanc 或标准模块。启动 `python -m scripts.corpus` 的环境的其余部分被视为可信：运行器进程自身的 Python 设置、`PATH`（它决定使用哪个 git 以及 leanc 运行的每个工具）和仓库的本地状态。运行任何项目之前，它拒绝（退出码 2，并给出项目名）含有 `*.py` 文件、名为 `leanc` 的顶层条目、符号链接、特殊文件或无法经 UTF-8 往返或含不可打印字符的文件或目录名的项目，以及作为符号链接的集合目录、项目目录或 pins 文件。每个 pins 条目除 `class`、`exit_code`、`status` 和 `gates` 外还含 `digest`（项目每个普通文件的路径、所有者执行位和内容的 sha256；64 个小写十六进制字符）；文件与 digest 不符的项目会被报告且不运行。然后它把退出码、状态和每个关卡的结果与 `tests/fixtures/corpus/pins.json` 比较。digest 不符、超时、崩溃、无法解析或结构错误的输出、没有 pin 的项目和没有项目的 pin 都算差异。它每个差异输出一行，最后输出摘要。退出码：只有无差异的完整运行输出 `CORPUS PASS projects=<n>` 并以 0 退出；有差异时为 1（`CORPUS FAIL ...`，或带差异的 `CORPUS PARTIAL ...`）；用法或环境问题为 2；无差异的 `--only GLOB` 运行（可重复；每个模式都必须匹配某个项目）输出 `CORPUS PARTIAL differences=0 ...` 并以 3 退出。其他选项：`--jobs N`（默认 2；使用 `wp` 关卡的项目最后逐一执行）、`--json`、`--write-pins`（运行每个选中的项目，记录 digest 和观察到的结果，保留每个条目的 class；新条目为 `pinned`；每个变化的条目输出一行 `pin written: <key>: ...`，包括 `digest <old> -> <new>`；若有项目没有结果或观察到的条目违反 pins 规则，则什么也不写并以 1 退出）。SIGINT 或 SIGTERM 会杀掉每个运行中的子进程及其后代进程（父进程已经退出的进程无法找到，会继续运行），放弃尚未开始的项目，删除工作目录，并以 130 或 143 退出，不输出 `CORPUS` 行。若任一层级出现重复键、状态不是 leanc 状态、退出码不是 leanc 为该状态给出的退出码、关卡不是由两个字符串组成的 `[gate, outcome]`、项目键或关卡字符串含不可打印字符，class `attack` 出现在集合 `atk`、`atk2`、`gaps` 之外、digest 缺失、为 null 或不是 64 个小写十六进制字符，或文件文本与 `dump_pins` 为其写出的文本不完全相同，pins.json 被拒绝（退出码 2）。在 REV 读取的 pins.json 可以使用任意格式，也可以没有 digest。这些集合的 class 为 `attack`（`gaps` 收录已知关卡缺口的复现项目）；其中的对照项目 `atk/i1x_included_ctrl`、`atk2/d1x_crc32_no_zlib`、`gaps/e8_ctl`、`gaps/e11_inc_harness` 以及其他所有集合的 class 为 `pinned`。`--pin-changes-since REV` 把工作树中的 `tests/fixtures/corpus/pins.json` 与 REV 中同一路径比较（git 以 `git --no-replace-objects -C <仓库>` 运行，不带任何 `GIT_*` 变量）；REV 必须是提交、是 HEAD 的祖先且不是 HEAD，否则退出码为 2。若 REV 中没有 pins 文件，它输出 `needs owner decision: no pins file at REV: the corpus is new` 并以 1 退出。无需所有者决定的变化：新增项目，以及 `attack` 条目在 digest 和 class 不变时由成功状态变为 COMPILE_ERROR、STATIC_ANALYSIS_WARNING、RUNTIME_TEST_FAILED、COUNTEREXAMPLE_FOUND、UNKNOWN 或 TOOL_ERROR。其他任何变化（删除、class 或 digest 变化、`pinned` 条目的任何变化、其他状态变化）都输出 `needs owner decision` 并以 1 退出。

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

完整测试需要 clang-18、gcc、CBMC 5.95.1 及其 `goto-cc` 与 `goto-instrument`（使用真实工具的 inductive 测试会运行它们；缺少 goto 工具或使用其他版本会让这些测试失败，绝不跳过）、bwrap、位于 /usr/ 的 llvm-symbolizer 和与 clang 的 LLVM 主版本相同的 llvm-dwarfdump（都在 llvm-18 软件包中），以及支持 AVX2 的 x86-64 CPU（SIMD 测试会执行 AVX2 代码）。WP 测试以及 `wp` 规格的完整性测试需要支持 `-print-machdep-builtin-macros` 的 Frama-C >= 27（已用 33 测试）以及 Alt-Ergo、Z3 与 CVC5（已安装 Frama-C 而缺少某个 prover 时，用到它的测试会失败，不会跳过）；Lean 测试需要 Lean 4。`tests/test_glibc_names.py` 需要 glibc 2.39 及其 libc6-dev 头文件、它们包含的 linux-libc-dev 头文件、`nm` 以及共享库 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2`（`leanc/rules/glibc_names.py` 固定的版本）；在其他 glibc 上它会失败，不会跳过。缺少某个工具时相关测试会被跳过，因此合并闸门需要全部工具。

## 限制

- `VERIFIED_BOUNDED` 受限于已批准的 harness；harness 是否忠实表达需求，仍需由人判断；`leanc spec strength` 给出它会放行的例子，但不能证明它足够强。报告把 harness 的 `LEANC_ASSUME` 列为被覆盖状态的上界，另外列出受保护头文件带进可编辑源文件的假设，并只把 `verification.input_bounds` 当作文档原样写出：没有工具拿它与 harness 比对。可编辑源文件定义非 const 的静态存储期对象时，报告会列出它们：结果只涵盖 harness 所做的调用顺序，从这些对象的初始值开始。
- 已批准程序从可编辑代码取得的名称列表（`spec review`、交互式 `spec approve`）只涵盖链接层名称，不包含只有可编辑代码自己使用的名称。每个指定的程序都已按其规则读取时列表即为完整；它并不显示可编辑代码进入已批准程序的所有途径。inductive harness 从不被读取，所以有 `inductive` 段的 spec 的列表永远不完整，而只有 inductive harness 从可编辑代码取得的名称不会列出。`compile.flags` 中指定的链接器输入（`-T` 链接器脚本、`-L` 和 `-l` 函数库）不会被读取：若可编辑代码没有定义某个列出的名称，它可能来自这样的函数库，而链接器脚本可以把驱动程序强定义的名称绑定到另一个定义。已批准程序中读取文件的内联汇编（`.incbin`、先用汇编器宏重新定义 `.error` 再 `.include`）不会被这个列表发现；关卡会拒绝这样的驱动程序。显式 COMDAT 组中的驱动程序定义读作强定义，不会列出，尽管同一组中的可编辑定义可以取代它。没有可用的沙箱（无 bwrap）时，已批准文件若包含临时副本之外的路径（例如指向项目的绝对路径），会从那里读取，该文件声明的名称算作函数库名称。函数库名称按 Lean C 固定的清单分类。Mach-O 目标文件：弱定义和 common 定义按同样规则从 `nm -m` 文本读取；这一点未在 macOS 上测试。读取期间若有信号终止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*` 目录。
- 已批准的 harness 或测试驱动程序可以从可编辑代码取得它用来对照的内容，而没有关卡会阻止，如果它只使用某个由可编辑代码定义的名称（`crc32` 的情形）。这样的项目可能在目标函数错误时仍得到 `VERIFIED_BOUNDED`。`leanc spec review` 会列出这些名称；批准前须由人判断。inductive harness 也可能如此，而审查对它什么都不列，因为从不读取该 harness：inductive harness 通过只有可编辑代码定义的函数来断言的项目，实测得到 `VERIFIED_INDUCTIVE`，这时检查是拿可编辑代码对照可编辑代码。对 `#include` 可编辑源文件，以及 harness 翻译单元与可编辑单元共有的定义（不论其含义），`inductive` 关卡以 `ERROR` 停止。
- `VERIFIED_INDUCTIVE` 相对于按原样编写的受保护 inductive harness：它涵盖其 `main()` 每条路径最多一次 claimed 调用的执行，且只针对强制检查类别与 harness 断言。harness 的 `LEANC_ASSUME` 是被覆盖状态的上界；声明的初始值、最后一个 `LEANC_ASSUME` 之前或第一次 claimed 调用之后的写入、包住断言的分支以及 helper 函数会进一步缩小它们，且不报告。断言弱，结论就弱：`examples/inductive_sponge` 只断言 `rc == SPONGE_OK` 与 `s->fill < SPONGE_RATE`，所以默默只吸收长输入一部分的代码在那里不会被发现。
- `inductive` 关卡的已知缺口：经由指针、从成员数组溢出到同一对象相邻字段或填充字节的访问（`p->a[i]`、指针运算、`q = p->a; q[i]`、复制模型），以及复制到字符串常量，都不会被报告（有界的 `cbmc` 关卡有同样的缺口；具名对象上的 `s.a[i]` 会被检查）。调用含循环的 CBMC 函数库模型（`strlen`、`strcpy`、`strncpy`、`strncat`）会使循环契约的写入集检查失败，因此这样的代码永远无法通过该关卡（不完备，但永远不是错误的通过）。
- `inductive` 关卡的修复规则（`CONTRACTS_ONLY_ROUND`、`INDUCTIVE_CODE_EDIT`）只限制修复代理：人写的、在大尺寸下放弃正确性的代码，在弱 harness 下仍可能得到 `VERIFIED_INDUCTIVE`；而使该关卡通过的正确代码修正必须由人来套用。
- sanitizer 只覆盖可信测试实际执行到的路径。
- 未对齐的访问（`*(const int *)(buf + 1)`）是未定义行为，`cbmc` 与 `inductive` 关卡不会报告它：只有 UBSan 会，而且只在测试执行到的输入上。需要对齐的向量加载目前会被拒绝，但只是记录布局步骤的副作用。读取未初始化的内存，CBMC（该值是任意值，读取本身不算违反）、sanitizer（ASan、UBSan、LSan）和 WP 都不报告；静态分析器只能找到其中一部分。
- CBMC 不对无函数体的函数（如 SIMD intrinsic）建模，也无法套用部分参数（如 `-ffast-math`、`-O2`、`-m*`）：前者使结果不确定，后者除非证明不改变所检查的程序（见上文 `compile.flags`），否则也是如此。在 `-O1` 及以上，CBMC 不检查的未定义行为（严格别名、`restrict`、错误的 `const`、`pure` 或 `nonnull` 属性）仍可能使构建结果的行为与 `VERIFIED_BOUNDED` 的程序不同。WP 在 Frama-C 的模型下证明代码：Frama-C 未套用的有语义影响的 `compile.flags` 项（如 `-funsigned-char`、`-O2`、`-fwrapv`、`-D`）会使结果无法成为 `PROVED`，因此这样的规格最多是 `UNKNOWN`。默认 `char` 未知是否有符号的构建目标（如 aarch64，也包括 `char` 实为有符号的 arm64 Apple 目标）需要显式的 `-fsigned-char` 才能得到 `PROVED`。与构建目标比较的只有 `char` 符号性：与 Frama-C `x86_64` machdep 的其他机器模型差异（类型大小、`long double`、对齐）不检查。`language.standard` 只披露、不检查：Frama-C 按 C11 解析，那里的其他标准不阻止 `PROVED`。
- 使用 `long double` 或 `_Complex` 的可编辑代码在含 `cbmc` 或 `wp` 的规格中得不到已验证的结果，使用它们的受保护头文件或 harness 在含 `cbmc` 的规格中也一样：CBMC 5.95.1 对两者的计算都与编译器不同（见“两个前端读法不同的词”一行）。系统头文件中内联函数的函数体不查找这些类型。带标识符的 `#pragma pack(push, name, N)` 被 gcc 与 clang 采用、被 CBMC 5.95.1 忽略，结构体布局因此不同（在单个文件上测得）；不检测。
- CBMC 5.95.1 不把“向无符号位域赋值”这个表达式的值提升为 `int`：`(s.level = x) - 3 < 0` 在编译出的程序中可以为真，在 CBMC 中为假。未检测；请重新读取该位域，不要使用赋值表达式的值。
- 宏比较只看按名称使用的预定义宏。用记号拼接（`##`）拼出的预定义宏名，以及两边工具中由系统头文件定义且取值不同的宏（例如 `M_PI`：glibc 在 `-std=gnu11` 下定义它，在 `-std=c17` 下不定义），都不在该比较之内。`cbmc` 与 `wp` 关卡的程序文本比较会看到不同的代码。
- `compile.flags` 的检查是一份拒绝清单，而不是允许清单。
- 受保护头文件不受可编辑代码规则约束。对 CBMC，程序文本比较会拒绝自身文本随工具变化、或其宏改变了系统头文件的头文件或 harness，除非 clang 把两份文本编译成相同的代码。它不比较快照之外的文本（系统头文件、以绝对路径给出的包含目录），所以 harness 若只在 clang 不成立的条件下包含某个系统头文件，仍会在不被察觉的情况下进入它。编译出的代码也不会显示差异中的每一种未定义行为（常量初始化式中的溢出、在所属块之后使用的复合字面量）。`wp` 关卡同样拒绝这样的头文件（见「程序文本与大小常量（WP）」）。仍未解决：CBMC 不应用的包含搜索选项（`-iquote`、`-isystem`、`-idirafter`）可能让 gcc 找到系统头文件，而 clang 跳过它已进入过的项目头文件；以项目之外的绝对路径给出的包含目录在沙箱中不可见，因此包括 clang 在内的每个工具都在没有它的情况下读取文件。受保护头文件中的 `#pragma CPROVER` 行会关闭 CBMC 自己的检查，在 `cbmc` 与 `inductive` 关卡中为 `ERROR`。
- 比以前更严格：文本随工具变化、且两份文本不能编译成相同 IR 的诚实代码也会被拒绝。已测量，以下每种情况以前是 `VERIFIED_BOUNDED`，现在是 `UNKNOWN`：把 `__LINE__` 当作值使用的宏写成跨多行的调用（gcc 给出第一行的行号，clang 给出最后一行的）；受保护头文件按编译器宏或标准宏选择不同的代码（`__GNUC__ >= 5` 时用 `__builtin_add_overflow`，`__STRICT_ANSI__` 下换用 `typeof` 的写法），在 `#ifdef __CPROVER__` 下调用 `__CPROVER_assert`，或在 `-O2` 构建中于 `#ifdef __OPTIMIZE__` 下声明属性；可编辑代码中的 `<stdatomic.h>` 操作、`FLT_ROUNDS`，以及 `-O2` 下的 `htonl` / `ntohl`；受保护头文件中的 `__TIME__`；规格定义 `NDEBUG` 时可编辑代码中的 `assert`；harness 中的 `#line`。编译器检测只选择不同标注的头文件，或定义了系统头文件会读取的宏的头文件，可以通过，但若该单元的 IR 因其他原因不同或无法比较，则不能：该单元在严格的 `-std=c11` 或 `-std=c17` 下于可编辑代码中使用 `assert`，有跨多行的 `assert`，写出非 `static` 的 `inline` 函数，或（对这种宏，在 `-O2` 构建中）包含 `<stdlib.h>`（其自带的 `inline` 函数不是 `static`）。严格标准下可编辑代码中的 `assert` 与 `LDBL_MAX` 同时出现时，也因同样的原因被拒绝。请让头文件对两个编译器给出相同的代码，或去掉该检测。
- 受保护头文件中具有外部链接的文件作用域声明允许可编辑代码定义并调用该名字，除非 Lean C 把它识别为库名字。Lean C 识别：它的 C 库列表、ISO C17、CBMC 5.95.1 有模型的函数、harness、inductive harness、测试驱动程序或可编辑单元的系统头文件声明的名字（语言标准与 CBMC 的 gnu 模式）、clang 认识的 C 库内建函数（在该单元中，以及在 gnu 模式下对受保护头文件声明的每个名字），CBMC 5.95.1 的模型内部定义并调用的两个辅助函数，以及 glibc 2.39 头文件声明（对 clang 和 gcc 使用 `_GNU_SOURCE`，以及对 clang 使用 C11 之前的 X/Open 模式）或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以默认符号版本导出的 3,011 个名字的固定列表（导出视图增加了 164 个名字，其中有 `capset`、`ruserpass`、`pivot_root` 和 `h_errlist`；它们只以较旧符号版本导出的名字不在列表中）。不在任何这些列表中的函数不会被识别：没有任何文件包含的其他库的函数，即使 `compile.flags` 用 `-l` 链接了该库（Lean C 不读取 `-l` 库导出的名字）。这是信任规则，而不是规则缺陷：harness 就是规格，受保护头文件声明了一个任何列表都不认识的名字，它就成为项目 API。实测：受保护头文件声明 zlib 的 `crc32` 原型（没有文件包含 `<zlib.h>`），harness 以 `crc32` 作为 oracle，可编辑代码以与目标函数相同的错误定义 `crc32`，结果为 `VERIFIED_BOUNDED`（实测；main 结果相同）。当固定列表只含 clang 的视图时（clang 18 看不到 glibc 的 `_Float128` 函数），以 glibc 的 `ilogbf128` 或 `strfromf128` 作为 oracle 的同样结构也得到 `VERIFIED_BOUNDED`；现在为 `SYMBOL_OVERRIDE`。目标函数也受这些列表约束，所以名字不在任何列表中的目标函数（例如 `crc32`）仍然被接受。
- CBMC 列表固定为 CBMC 5.95.1，glibc 列表固定为 glibc 2.39 的头文件（233 个公开的 libc6-dev 头文件，包括 `gnu/libc-version.h`，各自以三种视图单独编译：clang `-std=gnu17 -D_GNU_SOURCE`；gcc `-std=gnu17 -D_GNU_SOURCE -E` 的输出再由 clang 解析，它增加 141 个 `_Float128` 函数，例如 `ilogbf128` 和 `strtof128`；clang `-std=gnu99 -D_XOPEN_SOURCE=600`，它增加 `gets` 和 `bsd_signal`。`regexp.h`、`sys/elf.h` 和 `sys/vm86.h` 在 x86-64 上在任何视图中都不能单独编译）。不在这个列表中的头文件不扫描，视图未定义的特性宏之后的声明也不扫描（例如 `re_comp` 和 `re_exec`，glibc 只在 `_REGEX_RE_COMP` 下声明它们；两者现在经由导出视图在列表中）。其他语言模式和特性宏不扫描；在本机上，`-std=c89`、`-std=c99`、`-std=c17`、`-std=c99 -D_POSIX_C_SOURCE=1` 和 `-std=gnu17 -D_XOPEN_SOURCE=700` 都没有在这些视图之外增加名字。名字取自每个头文件的整个翻译单元，因此有一个名字来自 Linux 内核头文件（`seqbuf_dump`，`<linux/soundcard.h>`）。测试从已安装的 cbmc 和本机头文件重新生成这两个列表，版本不同时失败。gnu 模式的视图使用带 CBMC 标准（`-std=gnuNN`）的 clang，而不是 gcc 或 `cbmc --preprocess`。因此，harness 或 inductive harness 中位于 `__clang__` 或 `__GNUC__` 条件之下、gcc 会进入而两个 clang 视图都跳过的系统 `#include` 不会增加任何库名字：可编辑代码就可以定义该头文件声明的名字，harness 比较的是可编辑代码与它自己（两种 harness 都实测过：`cbmc` 与 `inductive` 关卡通过，结果是 `VERIFIED_INDUCTIVE`）。单元内建函数的事实取决于 `compile.flags`（`-fno-builtin`、`-ffreestanding`）以及严格或 gnu 的 `-std`；ISO C17 列表、glibc 列表和 gnu 模式探测与它们无关。
- 比以前更严格：外部函数或对象（包括目标函数）不能再使用库名字，即使受保护头文件声明了它。目标函数失去豁免，是因为受信任的代码按名字调用库函数：CBMC 5.95.1 的库模型相互调用（`exp2` 调用 `pow`，`copysign` 调用 `fabs`，舍入函数调用 `fabs` 和 `fegetround`），而 glibc 的头文件会给定义了 `__OPTIMIZE__` 的 harness 提供内联函数体（`atof` 调用 `strtod`）。因此名为 `pow`、`fabs` 或 `strtod` 的目标函数会在 harness 用来比较它的 oracle 内部运行，这样的项目在目标函数有错误时得到 `VERIFIED_BOUNDED`（实测；main 对这三个名字结果相同）；现在它们以 `SYMBOL_OVERRIDE` 使完整性失败。这条规则覆盖所有库名字，而不只是模型调用的名字，所以即使 harness 从不调用 `exp2`，名为 `pow` 的目标函数也会失败。这包括 ISO C17 名字、clang 的 gnu 模式内建函数（`index`、`bzero` 等）、gnu 模式系统头文件声明的名字，以及 3,011 个 glibc 名字，其中有许多普通单词，例如 `send`、`recv`、`link`、`error`、`pause`、`select`、`poll`、`wait`、`stat`、`access`、`sync`、`times`、`glob` 和 `index`。可编辑代码定义这样的名字为 `SYMBOL_OVERRIDE`；调用这样的名字为 `DANGEROUS_IMPORT`（除非它在允许清单中），即使 harness 和测试驱动程序定义了它。两种情况下完整性都是 `FAIL`，运行以 `STATIC_ANALYSIS_WARNING`、退出码 11 结束。没有受保护头文件声明的名字可以在可编辑文件中改名或改为 `static`。受保护头文件声明的名字不能改为 `static`（clang 拒绝在头文件的外部声明之后出现 `static` 定义），因此必须在受保护头文件、harness 和测试驱动程序中改名，并重新批准 spec（`leanc spec approve`）；消息会这样说明，只能编辑可编辑文件的修复循环无法修复它。调用受保护头文件只给出原型的库函数（例如 `strncasecmp`）为 `DANGEROUS_IMPORT`（除非它在允许清单中）；不修改受保护文件时，唯一的修复是改为调用允许的函数。通过受保护头文件的宏或 `static inline` 辅助函数调用也可以，但这会修改受保护头文件并需要重新批准。受保护头文件声明、harness 和测试驱动程序定义的保留名字钩子（例如 `void __flog_trace(int);`），在可编辑代码调用它时为 `DANGEROUS_IMPORT`；在 main 上它能通过（实测：main 上为 `VERIFIED_BOUNDED`，现在为 `STATIC_ANALYSIS_WARNING`）。使用库名字的目标函数为 `SYMBOL_OVERRIDE`，修复同样是在 spec、受保护头文件、harness 和测试驱动程序中给目标函数改名，并需要重新批准。
- 比以前更严格：只由受保护头文件声明的导入（项目 API），或受保护头文件自己的宏或 `static inline` 辅助函数调用、且不因其他理由是库名字的保留名字（不论在哪里声明，或完全没有声明），必须由另一个可编辑文件或每个原生驱动程序（`tests.driver`、`lean.vectors.driver`）定义；否则为 `DANGEROUS_IMPORT`，因为原生程序会从项目从未指定的系统库取得这个名字。实测：可编辑代码使用的受保护头文件宏 `#define FLOG_NOTE(m) ((void)__libc_system(m))` 以前在 sanitizer 关卡中执行了它的 shell 命令，结果为 `UNKNOWN`（退出码 20）；现在完整性以 `DANGEROUS_IMPORT` 失败，sanitizer 关卡不运行；把 `__libc_system` 的原型从头文件移到可编辑代码中，结果相同。受保护头文件声明的 `xdr_int`（sanitizer 运行时以弱拦截函数定义、任何列表都不认识的名字），可编辑代码调用它而项目中没有人定义它，以前能通过完整性，现在为 `DANGEROUS_IMPORT`；受保护头文件给出原型、可编辑代码调用的 libc 的 `capset` 和 `ruserpass` 现在是库名字（`DANGEROUS_IMPORT`，退出码 11，而不是 `UNKNOWN`，退出码 20）。harness 和测试驱动程序定义的钩子（例如通过头文件宏调用的保留名字 `__proj_trace`）仍然通过。没有原生驱动程序的 spec 不受影响。这条规则检查 spec 指定的每个驱动程序，即使 `gates` 不含构建它的关卡：`gates: [compile, static_analysis, cbmc]` 的 spec，harness 定义了受保护头文件声明、可编辑代码调用的名字而测试驱动程序没有定义，以前为 `VERIFIED_BOUNDED`，现在为 `DANGEROUS_IMPORT`，只有受保护头文件的代码调用的保留名字也一样；修复是在驱动程序中也定义这个名字，或删去 `tests` 块，两者都需要重新批准。代价：用 `-l` 链接外部库、其受保护头文件自己重新声明该库的函数（而不是包含该库的头文件）、可编辑代码直接调用这些函数的 spec，现在会失败；使用该库自己的头文件时，这样的调用以前就已是 `DANGEROUS_IMPORT`。
- 受保护头文件宏指名的库对象（`#define F optarg`）仍然被接受：这是已批准头文件自己对库对象的使用。可编辑代码只经由受保护头文件自己的宏或 `static inline` 代码到达的非库、非保留名字（函数或对象）也仍然被接受，不需要原生定义（它不是上文意义上的项目 API）；只有这样到达的保留名字需要驱动程序的定义。受保护头文件既声明又从宏调用的名字属于第二类。
- sanitizer 插桩的测试二进制文件本身定义了任何列表都不认识的非保留名字（sanitizer 运行时的弱拦截函数，例如 `cfree` 和 30 个 `xdr_*` 名字、运行时内部函数，以及 `_end`、`_init`、`data_start` 等 crt 和链接器符号）；库导出列表无法覆盖它们，所以上面的原生驱动程序规则要求定义证据。这个证据是驱动程序的目标文件，而不是链接结果：对 sanitizer 运行时也以弱符号定义的名字（`xdr_int`），驱动程序的弱定义在链接时输给运行时；链接器自己赋值的名字（`_end`）即使驱动程序定义了也不属于驱动程序；两者都算作已定义（实测：完整性通过；调用这样的 `xdr_int` 的测试会失败，但与名为 `_end` 的驱动程序对象比较的测试读到的是 0 而不是驱动程序的值，所以返回 0 的错误代码会通过）。没有测试失败时关卡通过，并在 `details["driver_bindings"]["replaced"]` 中列出它们。
- 受保护头文件的宏或 `static inline` 辅助函数调用某个函数或读取某个库对象时，可编辑代码可以通过该宏或辅助函数使用它。头文件宏体中的对象名字无需任何调用证据即被接受（例如 `#define NOCASE_FIELD optarg`），经由头文件宏传给可编辑宏时也一样，除非可编辑文本自己声明了该名字。
- 头文件内部的类对象别名（`#define CMP strcasecmp` 再 `CMP(...)`），或头文件中函数名与其 `(` 之间的换行或注释，不算作头文件调用。使用这种宏的可编辑代码会以 `DANGEROUS_IMPORT` 被拒绝。
- 经由系统宏到达的库对象不算作头文件代码（glibc 的 `#define stdin stdin` 使 `stdin` 来自系统宏）。`stderr` 和 `stdout` 在导入允许清单中，因此可编辑代码使用的受保护头文件宏（如 `#define NOCASE_LOG(m) fprintf(stderr, "%s\n", (m))`）可以通过。`stdin` 不在其中：读取 `stdin` 的受保护头文件宏或受保护的 `static inline` 辅助函数，会使使用它的可编辑代码在完整性关卡以 `DANGEROUS_IMPORT` `'stdin'` 失败，尽管它在 main 上通过完整性关卡。这是已知的误报失败。
- 大于 512 MiB 的 clang JSON AST 为 `ERROR`（`TOOL_ERROR`，退出码 30）。由于 clang 对每一层都缩进，其大小随表达式嵌套深度呈二次增长：一个包含约一千个以上连锁运算符的表达式就会超过上限。请拆分这样的表达式。
- 完整性关卡对每个可编辑单元运行三次 clang，对 harness 四次，对 inductive harness 四次，对测试驱动程序两次，受保护头文件声明了函数或对象时再运行一次探测：只有一个可编辑文件、没有 inductive harness 的项目共十次。每个不同的原生驱动程序再加一次 clang 编译和一次 `nm` 运行（只有测试驱动程序时为两次，另有单独的 Lean 向量驱动程序时为四次）；编译驱动程序的时限为 `compile.timeout_s`，sanitizer 关卡与 Lean 向量链接这个目标文件。两者各自只用已批准文件再编译一次驱动程序，两个目标文件不同时（`__TIME__`）共编译三次。包含大型系统头文件（`<immintrin.h>` 产生 165 MB 的 AST）的 harness 或单元需要数秒，而不是不到一秒。
- 配置了的 harness 或测试驱动程序无法预处理时，完整性关卡为 `ERROR`，即使本次运行的关卡不使用它。原生驱动程序（`tests.driver`、`lean.vectors.driver`）无法用 sanitizer 构建的选项编译时，完整性关卡也为 `ERROR`（退出码 30），即使本次运行的关卡不构建它；以前这样的驱动程序只会使 sanitizer 或 Lean 构建失败。
- 检查可编辑代码是否定义了 harness 定义的 CBMC 检查只覆盖 verify 单元（vacuity 单元是同样的可编辑代码）。定义在同一文件同一行的成对定义（例如同一段受保护头文件文本）按含义比较（见上文“共享定义”）。未比较的情形：只有原生驱动程序调用、位于 harness 未包含的受保护头文件中的 `inline` 函数，且包含它的文件所定义的类型会改变其含义。不会被发现的情形：可编辑代码经由类型转换写入已批准的 `const` 对象。这是未定义行为，CBMC 执行该写入而不报告，测试只有在实际执行该写入时才会显示出来。
- CBMC 5.95.1 对部分普通字面量的解码与 clang 不同，且没有规则拒绝它们：后接十进制数字的八进制转义（`"\08"`、`"\1234"`）、`\e` / `\E`，以及 `-funsigned-char` 下大于 0x7f 的字符常量（`'\xff'`）。
- WP（Frama-C）以自带的 C 库头文件代替 clang 编译的系统头文件，而库宏展开成的内容与库所声明的类型都不参与比较。两边都定义的约 2,250 个整数常量中，有 38 个在 Frama-C 33.0 的头文件与 glibc 2.39 中的值不同，例如 `SOMAXCONN`（128 与 4096）、`NGROUPS_MAX`（8 与 65536）、`IOV_MAX`（255 与 1024）、`LOGIN_NAME_MAX`（8 与 256）、`IEXTEN`，以及 `RLIMIT_*`、`RTLD_*` 与 `NL_*` 名称。索引取决于其中之一的程序，可能在原生执行时越界写入却仍为 `PROVED`（以 `SOMAXCONN` 测得）。两边都声明的 170 个类型名称中，有 13 个整数类型的宽度或有无符号不同：`clock_t`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`blksize_t`、`suseconds_t`、`key_t`、`char32_t`、`fexcept_t`、`regoff_t`、`reg_errcode_t` 与 `nl_item`（`clock_t` 在 Frama-C 中是 32 位无符号类型，在 glibc 中是 64 位有符号类型）。依赖其中之一的程序，不论是直接写出名称、经由 `tv_usec` 之类的成员，还是经由函数的返回值，都可能在原生执行时越界写入却仍为 `PROVED`（以 `clock_t` 与 `ino_t` 测得）。没有以 `sizeof`、`_Alignof` 或 `offsetof` 写出的大小也不比较。
- 比以前更严格：有些原本可以是 `PROVED` 的诚实规格现在是 `TOOL_ERROR`。已测量：受保护头文件只在 `#ifdef __GNUC__` 或 `__clang__` 下定义属性或 `__builtin_expect`，且代码用到它（Frama-C 的预处理器两者都不定义；这里没有 `cbmc` 关卡那样的编译结果比较）；按 `__FRAMAC__` 选择的分支；项目代码中的 `__FILE__`、`__TIME__` 或 `#pragma region`；在严格的 `-std=c17` 下，头文件自带 `#ifndef M_PI` 或 `#ifndef PATH_MAX` 定义（此时只有 Frama-C 的库定义该宏）；在包含用到该名称的系统头文件之前，`#define` 了 `min`、`max`、`abs`、`NULL` 或 `__STDC_LIMIT_MACROS` 之类的名称；`compile.defines` 中有系统头文件会读取的名称，例如 `_FORTIFY_SOURCE`、`_REENTRANT` 或 `__STDC_LIMIT_MACROS`；项目文件中的 `#pragma pop_macro`；文本取决于编译器的契约，例如用到按编译器定义的宏；不是 UTF-8 的字符串字面量；Frama-C 以不同大小声明的库类型的 `sizeof`（`va_list`、`FILE`、`fpos_t`、`struct stat`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`clock_t`、`jmp_buf`、`sigset_t`、`siginfo_t`、`struct sigaction`、`struct msghdr`、`struct sockaddr_in`、`struct termios`、`struct rusage`、`struct utsname`、`struct group`、`pthread_mutex_t`、`pthread_cond_t`、`pthread_attr_t`、`sem_t`、`regex_t`、`fenv_t`、`max_align_t`）、带 `mode` 属性的类型与变长数组的 `sizeof`；以及使用 `<stdatomic.h>` 操作的源文件（其宏只在两个库之一中写出 `sizeof`）。
- Frama-C 的预处理命令只在 Frama-C 33.0 上测量过；不替换 `%args` 的版本会让 gcc 因这个字面参数而失败（`ERROR`）。
- 栈帧大小检查以 `-O0` 度量每个函数。较高 `-O` 下的内联可能合并栈帧，调用链的总深度也不检查。受保护头文件若依 `__OPTIMIZE__` 选择函数体，度量的是 `-O0` 下的版本（可编辑代码不能使用 `__OPTIMIZE__`）。受保护头文件若把自己标为系统头文件（`#pragma GCC system_header`，或标志为 3 的 linemarker），会像以前一样隐藏自身的 VLA 警告；受保护头文件中的诊断 pragma 也能关闭之后代码的 VLA 警告，此时栈帧检查只看得到 `-O0` 下生成的函数中的 VLA。
- `PROVED` 只相对于已批准的 ACSL 契约成立，且以 WP 的内存与机器模型为前提。`assumptions` 列出 Frama-C 性质报告中未经证明就采用的内容：受保护头文件里的每个公理列出名称，每条 admit 子句与没有函数体的函数的每条契约子句完整列出，另外列出它们导入的每个 Why3 模块的名称（`import why3: ...`；该报告不含这些模块的公理），以及所有内联汇编的位置（Frama-C 认为它只改变其列出的输出，即使带有 `"memory"` clobber）；来自 Frama-C 自己头文件的只列函数名与公理数量（全部内容在 `wp` 阶段的 `details.assumed_properties`）。没有时写明 `none`，无法列出时也会说明；判定不受影响。受保护头文件中的递归逻辑定义与 inductive 谓词不在该报告中。在那里声明、但既没有定义也没有 `reads` 子句的谓词或逻辑函数也不在其中：WP 认为它与指针参数所指的内存无关，因此前置条件 `sorted(a, n)` 在函数写入 `a` 之后仍被当成成立。`assumptions` 也会重复 Frama-C 的警告，相同文字只列一次并附上它指出的每一行。请特别留意 `[wp:union]` 警告：WP 没有为 union 各成员共用内存建模，因此写入一个成员再读取另一个成员的函数即使是错的，仍可能得到 `PROVED`。
- 修复策略是纵深防御（文本规则）；真正的防线是受保护的 harness 加上独立验证器。
- C++20 没有形式化关卡（CBMC 无法解析现代 C++，ESBMC 尚未集成），因此 C++ 的最佳结果是 `UNKNOWN`。
- Lean 证明的是模型，它与 C 代码之间只通过差分测试向量连接。
- bubblewrap 不是虚拟机；高风险工作请在独立的容器或 VM 中运行。

更多文档（繁体中文）：[架构](docs/architecture.md) · [规格格式](docs/spec-format.md) · [状态语义](docs/status-semantics.md) · [信任模型](docs/trust-model.md) · [安全性](docs/security.md) · [实验](docs/experiments.md) · [Roadmap](docs/roadmap.md)
