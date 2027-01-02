# 命令、状态与设置

[README](../README.zh-Hans.md) · [English](commands.md) · **简体中文** · [繁體中文](commands.zh-Hant.md)

本页列出 Lean C 的全部命令、选项、状态、退出码与环境变量。当 [README](../README.zh-Hans.md) 中的简短表格不够用时，请查阅本页。本页也解释各个术语，以及批准规格之前看到的审查画面。

目录：

- [`leanc doctor`](#leanc-doctor)
- [可选工具](#可选工具)
- [术语](#术语)
- [已批准程序从可编辑代码取得的名称](#已批准程序从可编辑代码取得的名称)
- [命令](#命令)
- [选项](#选项)
- [`leanc spec strength`](#leanc-spec-strength)
- [状态与退出码](#状态与退出码)
- [环境变量](#环境变量)
- [LLM provider](#llm-provider)

## `leanc doctor`

`leanc doctor` 会实际运行每个工具，并为每项失败的检查给出修复方法；有必需的检查失败时以 exit 30 结束。加上 `--json` 可获得机器可读输出（`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`）。如果 bubblewrap 沙箱不可用，sanitizer 测试会被跳过，整体状态最多只能是 `UNKNOWN`（见 [安全性](security.md)）。

Ubuntu 24.04 的 `cbmc` 软件包是 CBMC 5.95.1，并同时安装 `goto-cc` 与 `goto-instrument`；只有 opt-in 的 `inductive` 关卡用到它们。doctor 中的 `goto-cc (inductive gate)`、`goto-instrument (inductive gate)` 与 `cbmc release pin (inductive gate)` 三行不是必需检查，因此永远不会造成 exit 30：它们报告这两个工具是否找得到，以及 `cbmc`、`goto-cc`、`goto-instrument` 是否都输出经过测试的版本标记 `(cbmc-5.95.1)`。否则 `inductive` 关卡为 `ERROR`。有界的 `cbmc` 关卡与 `wp` 关卡只在 CBMC 5.95.1 与 Frama-C 33.0 上测量过：换用其他版本时它们照常运行，也可以通过，但 `leanc doctor` 与报告的假设会写明这一点。

## 可选工具

Frama-C/WP、Lean 4、`clang++` 以及 `inductive` 关卡用到的另外两个 CBMC 工具都是可选的；README 说明[各自的作用](../README.zh-Hans.md#可选工具)。

`leanc doctor` 会报告上述每个工具。Frama-C 那一行只有在 `wp` 关卡真能运行时才显示正常：版本 33 或更新、有 `why3`，并且 OCaml 编译器能编译 Lean C 对 WP 的修正。缺少某个工具时，相关测试会被跳过，而不是失败（缺少 `goto-cc` 或 `goto-instrument`，或者 CBMC 版本不是 5.95.1，会让使用真实工具的 inductive 测试失败，而不是跳过）。

## 术语

表中的“V2”指可选工具：C++20、Frama-C/WP 与 Lean 4。

| 术语 | 含义 |
|---|---|
| 项目根目录 | 最近一个含 `leanc.yaml` 的上级目录，否则为规格文件所在目录；可用 `--project-root` 覆盖。`spec draft` 没有规格文件，未给出 `--project-root` 时使用当前目录 |
| 规格（`spec.yaml`） | 可信契约：目标签名、契约、源文件、编译/分析/测试/CBMC 设置、必需 `gates`。格式见 [docs/spec-format.md](spec-format.md) |
| 受保护文件 | 规格、`sources.headers`、`verification.harness`、`tests.driver`、`inductive.harness`，以及 V2 的 ACSL 头文件、Lean spec/vectors。生成与修复永远不会写入这些文件 |
| 可编辑文件 | `sources.editable`，规格有相应段落时另有 `lean.proofs` 与 `inductive.contracts`：修复唯一能写入的文件（`generate` 只写 `sources.editable`）。它们不计入批准的哈希 |
| 批准 | `leanc spec approve` 把规格的语义哈希与每个受保护文件的 SHA-256 绑定进一条记录，并用 `LEANC_HOME`（默认 `$XDG_CONFIG_HOME/leanc`，未设置 `XDG_CONFIG_HOME` 时为 `~/.config/leanc`）中的密钥签名。任何改动都会导致 `SPEC_UNAPPROVED`，直到重新批准为止，而且 `version` 必须递增。回滚账本会拒绝已被取代的批准 |
| 规格草案 | `leanc spec draft` 写入 `drafts/<id>/`，并标记为 `provenance: ai-draft`：规格，以及模型给出的接口头文件、harness 与测试。草案的 YAML 无法读取或被规格 schema 拒绝时，会带着错误与被拒绝的 YAML 再问模型一次。在人工审查并批准之前，草案永远不受信任 |
| 关卡（gate） | 一个验证阶段：`compile`、`integrity`（强制；在编译关卡通过后运行）、`static_analysis`、`sanitizer`、`cbmc`、opt-in 的 `inductive`，V2 另有 `wp`、`lean`。必须每个必需关卡都运行且通过，才算成功 |
| 运行（run） | 每次 `generate` / `verify` / `repair` / `run` 都会创建 `.leanc/runs/<run_id>/`。`spec draft` 会创建 `.leanc/runs/draft-<UTC 时间戳>-<hex>/`，用来存放它的 `leanc.log` 以及真实 provider 的 `llm/` transcript；除非命令中止（见 exit 2），其中不会写入 `run.json`，所以 `report latest` 会跳过它。`spec strength` 同样只创建 `.leanc/runs/strength-<UTC 时间戳>-<hex>/`，内含 `leanc.log` 和 `strength.json` |

## 已批准程序从可编辑代码取得的名称

已批准程序从可编辑代码取得的名称。交互式 `spec approve` 的审查画面和 `leanc spec review SPEC` 按链接层名称（不含宏、类型和文件内局部名称）列出函数与对象，按程序分三类行：已批准程序使用、链接进该程序的已批准文件都没有定义、且不是函数库名称的名称，在该程序中只有可编辑代码（AI 编写的部分）能定义它们（另一个已批准程序可能自己定义同一名称）；原生驱动程序只以非强定义形式定义的名称（`nm` 类型不是强定义 `T`、`D`、`B`、`R`，不是局部字母，也不是未定义的 `U`、`w`、`v`：弱定义 `W`/`V`、common `C`、unique `u`、间接 `i`、绝对 `A`、未知字母），链接时可编辑代码中的定义会取代驱动程序自己的定义或与之冲突（完整性关卡拒绝这样的可编辑定义）；以及 harness 在 harness 文件以外的文件（通常是受保护头文件）中定义的名称，可编辑代码也能编译同一定义，CBMC 对两者只保留一个函数体（只有当该定义在两者中含义相同时，cbmc 关卡才会通过）。

目标函数总是第一行。已批准程序从这些名称得到的，就是或可能是可编辑代码定义的内容：如果 harness 检查 `crc_two(b) == crc32(0, b, 2)`，而 `crc32` 只在受保护头文件中声明，那么它可能比较的是可编辑代码与可编辑代码，结果仍可能是 `VERIFIED_BOUNDED`。（测试驱动程序与它自己的 `__attribute__((weak))` `crc32` 比较时不会如此：完整性关卡拒绝可编辑代码中的那个定义，见下方“[驱动程序的定义](gate-integrity.zh-Hans.md#驱动程序的定义clinux)”。）这个列表只用于显示：它从不阻止批准，也不改变批准记录、账本、`spec approve` 的 JSON 或任何验证结果。列表完整只表示每个指定的程序都已按这些规则读取，不表示可编辑代码没有其他途径进入已批准程序（见“[限制](limitations.zh-Hans.md)”）。它在一个临时副本（`/tmp/leanc-review-*`，结束后删除）中计算；副本中有受保护文件，并在每个可编辑路径（`sources.editable`、`lean.proofs` 和 `inductive.contracts`）放一个占位文件，其第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。

Lean C 从不打开可编辑文件，沙箱内的工具只看得到副本、系统目录和工具自身所在的目录，因此只要项目不在这些目录之内，可编辑文件的内容、是否存在、类型和大小既不影响列表，也不影响运行时间。以 `#include` 包含可编辑文件的已批准程序（也包括经由 `__has_include` 或包含搜索顺序）会在占位文件上失败，显示为 `NOT READ`（“includes the editable file ...”）；内联汇编中普通的汇编器 `.include` 也同样失败，但只是尽力而为：已批准程序中的内联汇编仍可能不被发现地读取文件（`.incbin`、汇编器宏）。

harness 用 `cbmc --show-symbol-table` 读取（其函数体和初始化式用到、自身没有函数体也没有初始化式的名称，以及位置在 harness 文件之外的外部定义；harness 文件自身中的定义，包括暂定定义如 `int g;`，算作 harness 自己的定义，可编辑代码在另一位置定义该名称时 cbmc 关卡以 `ERROR` 停止），每个原生驱动程序用 `clang -c`（sanitizer 构建的选项）和 `nm` 读取。不论 `spec.gates` 如何，inductive harness 以外的每个指定程序都会被读取；`spec.gates` 中没有关卡使用的程序为 `NOT READ` 时，原因会说明这一点。

inductive harness（`inductive.harness`）从不被读取：它永远是一行 `NOT READ`（工具栏为“not read by any tool”），所以有 `inductive` 段的 C spec 的列表永远不完整，`spec review` 对它 exit 30（C++ spec 不计算列表，退出码为 0）；`inductive.harness` 与 `verification.harness` 是同一个文件时，该文件只作为有界 harness 读取一次，inductive 那一行仍是 `NOT READ`，而只有 inductive harness 从可编辑代码取得的名称不会列出；批准者必须阅读该 harness 的文本。当可编辑代码可以定义某个名称（不是 `main`、`nondet_*` 名称、保留名称，也不在 Lean C 的 C 函数库清单中），且按完整性关卡的同一规则它不是函数库名称时，才会列出。

无法读取的程序（工具缺失、工具失败、超时、输出无法解析、文件缺失或读取期间被改动、包含了可编辑文件）显示为 `NOT READ` 并附原因，绝不显示为空列表。每个工具步骤最多 30 秒，整个读取最多 120 秒，与 `verification.timeout_s` 无关；未能及时读取的程序为 `NOT READ`。工具启动前，交互式 `spec approve`（以及文本模式的 `spec review`）向 stderr 输出一行，说明这个上限。`spec approve --yes` 不运行任何工具，只多输出一行，指向 `leanc spec review`。C++ 规格不计算这个列表。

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

## 选项

通用选项：

| 选项 | 适用命令 | 作用 |
|---|---|---|
| `--json` | `report` 以外全部 | stdout 只输出单个 JSON 对象，日志写到 stderr |
| `-v` | `report` 以外全部 | 详细日志写到 stderr |
| `--project-root DIR` | spec、generate、verify、repair、run、report | 覆盖项目根目录 |
| `--gates a,b` | spec strength、verify、repair、run | 只运行规格关卡的子集（结果最多 `UNKNOWN`）；对 `spec strength` 是判定改动程序的关卡 |
| `--fail-fast` | spec strength、verify、repair、run | 第一个未通过的关卡之后就停止 |
| `--timeout-scale X` | spec strength、verify、repair、run | 工具超时乘以 X（0.01 到 100）；固定时限不随之缩放，例如 WP smoke test 中每个 prover 的 2 秒与 4 秒 CPU 时间、工具版本探测 |
| `--jobs N` | spec strength、verify、repair、run | 一个关卡内最多同时运行几次工具（1 到 64；默认为 `LEANC_JOBS`，否则为 CPU 数，最多 4）。只有当各次运行的内存上限之和不超过空闲内存时才会并行：默认的 `memory_mb: 4096` 下，两次 CBMC 运行需要 8 GB。这个数字只改变时间：判定、文字及其顺序都相同（有两个例外，单一作业的任意两次 verify 也一样：几乎用满时限的运行可能完成也可能超时；SAT 求解器的某次调用所需的时间接近 Lean C 改问第二个求解器之前等待的时间时，两者都可能给出回答，所以写明的求解器、反例的值、原生重放的输入以及重放的发现可能不同）；重叠运行的时长之和会大于关卡所用时间；提前启动但用不到的运行会被停止，也不列入记录。`wp` 关卡的证明与 smoke test 旁边不运行任何东西 |
| `--no-sandbox` | spec strength、verify、repair、run | 不使用 bwrap；动态测试会 `SKIPPED`，结果最多 `UNKNOWN` |
| `--allow-unsandboxed` | spec strength、verify、repair、run | 危险：在没有沙箱的情况下运行不可信的测试程序（只有这个标志能这样做，`leanc.yaml` 不行） |
| `--check-unapproved` | spec strength、verify、repair、run | 对未批准的规格运行关卡，结果仅供参考；状态仍是 `SPEC_UNAPPROVED`（`spec strength` 没有状态，会写明规格未批准） |
| `--provider mock\|openai`、`--mock-dir D`、`--llm-timeout S` | spec draft、generate、repair、run | 选择 LLM |

## `leanc spec strength`

`leanc spec strength` 给出已批准的检查没有发现的具体程序。它需要一份已经通过各判定关卡的实现，所以在生成之后使用；修改 harness、测试或契约后，也可以在重新批准之前加上 `--check-unapproved` 使用。每个改动程序与当前代码只在一个函数本体内有一处不同：换一个运算符、常量加一、`if` 恒假或恒真、`return 0`、去掉一条语句或一个 `for` 条件，或者函数从第二次调用起立即返回。不能编译的改动，以及优化后（`-O2`）目标文件与原程序相同的改动会被丢弃。其余的先经过编译与完整性关卡，再由判定关卡判定：规格中的 `sanitizer` 和 `cbmc`，或 `--gates` 指定的关卡。

`inductive`（会同时加入 `cbmc`）、`wp`、`lean` 只有被指定时才运行，与较便宜的关卡同时指定时，只判定所有较便宜的关卡都通过的程序。改动程序按固定的伪随机顺序取用；最多验证 `--max-mutants` 个（默认 40），超过 `--time-budget` 秒（默认 600）后不再开始新的，但不会中断正在运行的那一个。`--fail-fast` 在第一个未通过的关卡之后跳过该改动程序的其余关卡：较快，但下面第二份列表会不完整。输出写明规格中没有参与判定的关卡，以及没有任何改动版本得到判定的已编译函数（由宏或头文件写成、Lean C 认不出它在源代码中的写法（例如 `int (f)(void) {`）、它的每个改动都被丢弃或拒绝，或运行在轮到它之前就停止），统计每个判定关卡的结果，并列出：

- 存活者：每个判定关卡都通过这个改动程序；
- 某个形式化关卡（`cbmc`、`inductive`、`wp`）通过、但另一个关卡没有通过的程序，例如只有测试发现的改动；
- 没有形式化关卡通过、也没有关卡否定的程序：超时、工具错误，或契约不再得到证明。

存活者不一定是错误的程序：它的行为可能与原程序相同，也可能是已批准的文字没有规定该行为。没有存活者也不表示规格是完整的：只尝试了这些小改动。此命令不改变任何判定、批准或项目文件，无论结果如何都以 0 退出（当前源代码没有通过判定关卡、Lean C 认不出任何可改动的函数，或运行期间批准或可编辑 C 代码以外的所列文件有变化时为 2；规格未批准时为 40）。

## 状态与退出码

| exit | 状态 | 含义 |
|---|---|---|
| 0 | `PROVED` | 必需的 `wp` 关卡证明了已批准的 ACSL 契约与所有 RTE 守卫（smoke test 无异常），WP 套用了每一项有语义影响的 `compile.flags` 以及构建的 `char` 符号性，且代码没有模型缺口。这是 `PROVED` 唯一的来源 |
| 0 | `VERIFIED_INDUCTIVE` | opt-in：满足 `VERIFIED_BOUNDED` 的全部条件，并且必需的 `inductive` 关卡通过。CBMC 以 DFCC 循环契约证明：受保护的 inductive harness 中按原样编写的 `main()` 的每一次执行（每条路径最多调用一次 claimed 函数，即 `inductive.functions` 中的函数），都满足在该路径上执行到的 harness 断言，且只检查强制检查类别；每个带契约的循环都以归纳法证明（进入时与一步之后的 invariant、assigns、decreases）；非 const 的 static 对象从任意值开始，内存分配总是成功。harness 的 `LEANC_ASSUME` 只是被覆盖状态的上界（harness 的其他代码也会缩小它们，且不报告）；未被 claim 的函数与额外的 `verification.checks` 类别只有有界结果；已知缺口见[限制](limitations.zh-Hans.md)。**永远不会升级为 `PROVED`** |
| 0 | `VERIFIED_BOUNDED` | 对已批准的 harness 允许的输入，在 unwind 界限内没有违反；所有循环都已完全展开；harness 不是 vacuous。**永远不会升级为 `PROVED`** |
| 10 | `COMPILE_ERROR` | 编译错误（或在 `warnings_policy: block` 下出现警告） |
| 11 | `STATIC_ANALYSIS_WARNING` | 在 `policy: block` 下有分析器发现，或违反完整性关卡 |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer 报告、退出码或输出错误，或 Lean 测试向量不符，包括只在项目自己的构建中出现的 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到具体反例（真实的执行路径，即使 unwind 不足也成立），或 Frama-C/WP 的证明器判定某个证明目标不成立（该失败带有目标的位置，但没有输入或路径）。`inductive` 关卡永远不会报告反例 |
| 20 | `UNKNOWN` | 无法下结论：unwind 不足、harness vacuous、某个输入在编译后的程序中失败而 CBMC 没有找到违反、关卡被跳过、只跑关卡子集、没有形式化关卡（C++）、目标未证明、WP 证明所依据的 `compile.flags` 或构建目标的 `char` 符号性未被 Frama-C 套用、WP 的模型不涵盖的代码（见[模型缺口](gate-wp.zh-Hans.md#模型缺口wp)）、`inductive` 关卡为 `INCONCLUSIVE`（循环没有契约、循环契约被拒绝或未证明、性质未证明、探针不可达、函数未声明）；另外，运行期间规格或所列文件被修改而撤回的成功 |
| 21 | `TIMEOUT` | 必需工具超时 |
| 30 | `TOOL_ERROR` | 工具崩溃或输出无法解析，或 `inductive` 关卡为 `ERROR`（CBMC 工具不是经过测试的版本、违反 harness 规则或可信符号规则）；另外，已建立的 provider 在生成过程中出错或生成的代码被拒绝时（`generate`、`run`），`run` 无法为生成建立 provider 时，以及需要修复但无法建立 provider 时（`repair`、`run`；验证的判定保留在 `initial_status` / `verification.status`，原因在 `messages`），也是这个状态 |
| 40 | `SPEC_UNAPPROVED` | 当前的规格与受保护文件没有有效批准 |
| 50 | `REPAIR_EXHAUSTED` | 修复循环结束但没有成功；修复循环不改动工作区 |
| 2 | — | 用法或输入错误。若命令此前已创建运行目录，该次运行会以状态 `TOOL_ERROR` 记录，`report` 对它返回 30（`spec strength` 从不写入运行记录） |
| 70 | — | 内部错误（traceback 写到 stderr） |
| 130 | — | 被中断（Ctrl-C） |

“没找到反例”不等于成功。超时、工具错误、无法解析的结果、被跳过的关卡，都不算成功。必需的 `inductive` 关卡未通过时，结果最好也只是 `UNKNOWN`；所有必需关卡都通过时，必需的 `wp` 关卡给出 `PROVED` 而不是 `VERIFIED_INDUCTIVE`。汇总规则见 [docs/status-semantics.md](status-semantics.md)。

## 环境变量

| 变量 | 含义 |
|---|---|
| `LEANC_HOME` | 批准密钥与账本目录（默认 `$XDG_CONFIG_HOME/leanc`，未设置 `XDG_CONFIG_HOME` 时为 `~/.config/leanc`）；请放在工作区之外 |
| `LEANC_JOBS` | `--jobs` 的默认值 |
| `LEANC_CLANG`、`LEANC_CLANGXX`、`LEANC_CBMC` | 工具路径 |
| `LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT` | `inductive` 关卡使用的 `goto-cc` 与 `goto-instrument`；未设置时搜索 `PATH`。它们与 `cbmc` 必须报告同一个经过测试的版本（5.95.1） |
| `LEANC_LLVM_DWARFDUMP` | 与 clang 的 LLVM 主版本相同的 `llvm-dwarfdump`（`cbmc` 关卡用它读取记录布局）；否则依次搜索 clang 真实程序所在目录、`/usr/lib/llvm-<主版本>/bin`、`/usr/bin/llvm-dwarfdump-<主版本>`，再是 `PATH` 上的 `llvm-dwarfdump-<主版本>` 和 `llvm-dwarfdump`，采用第一个与 clang 主版本相同的；都不相同时，把找到的第一个报告为版本不符 |
| `LEANC_CADICAL` | 第二个 SAT 求解器，`cadical` 2.1.2（随 Lean 4.35.0 提供）或 1.7.3（Ubuntu 24.04 的 `cadical` 软件包）；未设置时使用 `lean` 旁边的那一个，然后搜索 `PATH`。不使用其他版本，也不使用含有字母、数字和 `_./+@,-` 以外字符的路径；设为其他值（例如 `none`）即关闭 |
| `LEANC_FRAMAC` | `frama-c`（>= 33，含 WP）；未设置时搜索 `PATH` 与 `/opt/opam/*/bin` |
| `LEANC_LEAN` | `lean`（含 `leanchecker` 的 toolchain）；未设置时搜索 `PATH` 与 `/opt/lean/*/bin` |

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
