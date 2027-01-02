# Lean C

[English](README.md) · [简体中文](README.zh-Hans.md) · **繁體中文**

規格優先、由獨立驗證器裁決的 AI C17 程式碼生成；C++20、Frama-C/WP 與 Lean 4 為可選部分。研究原型。

程式碼由 AI 撰寫，但正確與否由獨立工具判斷：Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC，以及可選的 CBMC 迴圈契約（opt-in 的 inductive profile）、Frama-C/WP 與 Lean 4。它們依據的是經人工批准並雜湊鎖定的規格。

```
需求 -> 規格草案（不受信任）-> 人工批准（雜湊鎖定、HMAC 簽章）
  -> 程式碼生成 -> 編譯 -> 完整性關卡 -> 靜態分析 -> sanitizer 測試
  -> CBMC ->（opt-in）inductive CBMC 迴圈契約 ->（可選）Frama-C/WP ->（可選）Lean 4
  -> 反例 -> AI 修復（政策檢查，最多 N 回合）-> 重新驗證 -> JSON / Markdown 報告
```

目錄：[結果的意義](#結果的意義) · [安裝](#安裝) · [快速開始](#快速開始) · [概念](#概念) · [指令](#指令) · [狀態與結束代碼](#狀態與結束代碼) · [關卡](#關卡) · [設定](#設定) · [LLM provider](#llm-provider) · [可選工具](#可選工具) · [範例](#範例) · [CI 與 AI agent](#ci-與-ai-agent) · [開發 Lean C](#開發-lean-c) · [限制](#限制) · [更多文件](#更多文件)

## 結果的意義

您寫下一個函式必須做什麼、要怎樣檢查，讀過之後批准。此後 AI 可以改程式碼，但不能改檢查；只有您要求的每一項檢查都執行過並且通過，Lean C 才回報成功。

成功有三種，由強到弱：

| 結果 | 它說明什麼 | 它不說明什麼 |
|---|---|---|
| `PROVED` | 對契約允許的每一個輸入，Frama-C/WP 都證明了您批准的契約 | 契約要求的是否正是您要的。證明依據的是 Frama-C 的 C 模型 |
| `VERIFIED_INDUCTIVE` | 包括 `VERIFIED_BOUNDED` 說明的一切；此外，CBMC 依據第二個檢查程式（inductive harness）的斷言檢查了您指定的函式，迴圈長度不限 | 第二個程式排除的輸入，以及它沒有斷言的性質 |
| `VERIFIED_BOUNDED` | CBMC 搜尋了檢查程式（harness）的每一次執行，其中每個迴圈都在固定輪數內結束，沒有發現錯誤 | harness 排除的輸入、它沒有斷言的性質，以及更大的輸入與更長的迴圈 |

Lean C 永遠不會把較弱的結果回報成較強的結果。其餘都不是成功：工具逾時、崩潰或被略過，或者沒有任何輸入能到達某項檢查、檢查因此毫無意義時，結果是 `UNKNOWN`、`TIMEOUT` 或 `TOOL_ERROR`。僅僅「沒有發現錯誤」永遠不會被回報為成功。

沒有工具能判斷您寫下的需求是否正確，這始終由您負責。還有哪些事沒有涵蓋，見[限制](#限制)。

## 安裝

需要 Linux 或 WSL2（以下指令以 Ubuntu 24.04 為例），以及 Python 3.11 以上。

請在本儲存庫的副本中執行這些指令：

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap python3-venv
python3 -m venv .venv            # 需要虛擬環境，因為 Ubuntu 內建的 Python 拒絕 pip install
. .venv/bin/activate             # 每個新的 shell 都要再執行一次
pip install -e ".[dev]"          # 執行相依：pydantic、PyYAML；開發：pytest
leanc doctor                     # 實測 clang、分析器、sanitizers、gcc、CBMC、goto-cc、goto-instrument、llvm-dwarfdump、CaDiCaL、bwrap 沙箱與網路隔離、LLM 設定
```

`leanc doctor` 會實際試用每個工具，並告訴您缺少的東西怎樣補上；有必要的工具不能運作時以 30 結束。您需要能正常運作的 bubblewrap 沙箱：沒有它就不執行測試，結果最多只能是 `UNKNOWN`。

這些檢查是用 CBMC 5.95.1（Ubuntu 24.04 提供的版本）與 Frama-C 33.0 量測的。其他 CBMC 版本或更新的 Frama-C 也能執行，此時 `leanc doctor` 與報告會寫明該版本沒有量測過；只有 `inductive` 關卡一定要用 CBMC 5.95.1。詳見 [`leanc doctor`](docs/commands.zh-Hant.md#leanc-doctor)。

## 快速開始

以下全部離線執行，不需要 API key。

```bash
leanc init demo                                   # 範本：spec.yaml、include/、harness/、tests/、src/、leanc.yaml
leanc verify demo/spec.yaml                       # SPEC_UNAPPROVED（exit 40）：沒有已批准的規格就不宣稱任何結果
# 由人審查 demo/spec.yaml、demo/harness/、demo/tests/、demo/include/ 之後：
leanc spec review demo/spec.yaml                  # 審查畫面，含已批准程式從可編輯程式碼取得的名稱
leanc spec approve demo/spec.yaml --by alice      # 互動確認；加 --yes 可略過
leanc verify demo/spec.yaml                       # VERIFIED_BOUNDED（exit 0）
leanc report latest --project-root demo           # Markdown；--format json 輸出 JSON
```

`spec approve` 會顯示您即將信任的內容，並要求您輸入 `approve`。最後一次 `verify` 為每項檢查印出一行，結尾如下：

```
  compile          PASS          compiled 1 file(s) ...
  integrity        PASS          source integrity OK: src/safe_array.c ...
  static_analysis  PASS          static analyzer: no findings in 1 file(s)
  sanitizer        PASS          3/3 test case(s) passed ...
  cbmc             PASS          CBMC: all 43 properties hold for the approved harness within unwind 9 ...
STATUS    VERIFIED_BOUNDED
```

用一個附帶缺陷的範例跑完整流程（生成 → 驗證 → 反例 → 修復 → 再驗證）：

```bash
cp -r examples/div_by_zero /tmp/dz
leanc spec approve /tmp/dz/spec.yaml --by alice --yes
leanc run /tmp/dz/spec.yaml --provider mock --regenerate
#   initial         COUNTEREXAMPLE_FOUND  (den == 0; INT_MIN / -1)
#   repair round 1: COUNTEREXAMPLE_FOUND  accepted (improvement; continuing)
#   repair round 2: VERIFIED_BOUNDED      accepted (verified)
#   STATUS          VERIFIED_BOUNDED
```

`--provider mock` 會重播範例 `mock/` 目錄中的固定 fixture。它是確定性的，並不代表 LLM 的表現；報告中會標示這是 mock 輸出。

## 概念

| 名詞 | 意義 |
|---|---|
| 規格（spec） | 檔案 `spec.yaml`：函式、用文字寫的契約、相關檔案、各項檢查及其界限 |
| harness | 一個小的 C 程式，用任意輸入呼叫您的函式，並斷言必須成立的事 |
| 受保護檔 | 規格、harness、測試與標頭檔。由您批准，AI 永遠不能寫入 |
| 可編輯檔 | 由 AI 撰寫的 C 檔（`sources.editable`） |
| 批准 | `leanc spec approve` 記錄每個受保護檔的雜湊並簽章。其中任何一個改變之後，狀態就是 `SPEC_UNAPPROVED`，直到您提高 `version` 並重新批准 |
| 關卡（gate） | 一項檢查，例如 `compile` 或 `cbmc`。規格列出的每個關卡都必須通過 |
| 執行（run） | 一次 `verify`、`repair`、`run` 或 `generate`。報告與工具的全部輸出保存在 `.leanc/runs/` |

harness 是規格的核心。以下是快速開始中那個 harness 的主要部分（有刪減，`demo/harness/safe_array_get_harness.c`）：

```c
size_t len = nondet_size_t();          /* 任意值 */
size_t idx = nondet_size_t();
LEANC_ASSUME(len <= MAX_LEN);          /* 呼叫者必須保證的事 */

int rc = safe_array_get(arr, len, idx, out);
LEANC_REACH("after_call");             /* 必須有輸入到達這裡，否則結果不算數 */

if (arr == NULL || out == NULL) {
    assert(rc == SAFE_ARRAY_ERR_NULL);
} else if (idx >= len) {
    assert(rc == SAFE_ARRAY_ERR_RANGE);
    assert(out_cell == out_before);    /* 沒有寫入任何東西 */
} else {
    assert(rc == SAFE_ARRAY_OK);
    assert(out_cell == storage[idx]);
}
```

CBMC 一次考慮假設允許的全部 `nondet_*` 輸入值，尋找會違反某個斷言、或讀到陣列之外的那一個。所以審查 harness 時有兩點最值得留意：排除得太多的 `LEANC_ASSUME`，以及要求得太少的 `assert`。

撰寫自己的規格：

1. 從 `leanc init` 開始，或用 `leanc spec draft` 讓模型寫一份草案。草案永遠不受信任。
2. 在 `spec.yaml` 中描述函式與各個檔案。快速開始中的 `demo/spec.yaml` 是一份完整的例子；說明見[全部欄位](docs/spec-format.md)。
3. 撰寫 harness，以及帶幾個案例的測試驅動程式。
4. 把全部內容重讀一遍（也用 `leanc spec review` 看一次），然後批准。
5. 程式碼通過之後，`leanc spec strength` 會在程式碼的副本上嘗試一些小改動，並列出您的檢查沒有發現的那些。這樣的改動也可能是無害的，需要您自己看過才知道。

給所有 agent 的規則：不得修改受保護檔，也不得代替人執行 `spec approve`。批准就是信任邊界。

## 指令

| 指令 | 用途 |
|---|---|
| `leanc doctor` | 檢查已安裝的工具與沙箱 |
| `leanc init [DIR]` | 由範本建立專案 |
| `leanc spec draft --id ID --requirement TEXT` | 讓模型把規格草案寫到 `drafts/` |
| `leanc spec review SPEC` | 顯示您將要批准的內容，以及上次批准之後的變更 |
| `leanc spec approve SPEC --by NAME` | 批准規格與受保護檔 |
| `leanc spec status SPEC` | 說明批准是否仍然有效 |
| `leanc spec strength SPEC` | 列出您的檢查放行的小改動 |
| `leanc generate SPEC` | 讓模型撰寫程式碼；此時尚未驗證 |
| `leanc verify SPEC` | 對目前的程式碼執行全部關卡 |
| `leanc repair SPEC` | 先驗證；有關卡不通過時讓模型修復程式碼 |
| `leanc run SPEC` | 全部流程：視需要生成、驗證、修復、報告 |
| `leanc report [RUN]` | 顯示某次執行的報告，預設為最近一次 |

很快會用到的選項：

- `--json`：輸出一個 JSON 物件，而不是文字（`report` 請用 `--format json`）。
- `--provider openai`：使用真正的模型（見 [LLM provider](#llm-provider)）。
- `--gates compile,cbmc`：只執行部分關卡；結果最多是 `UNKNOWN`。
- `--timeout-scale 3`：給各工具三倍的時間。
- `--no-write`：不把修復後的程式碼寫回您的檔案。如果做過修復，exit 0 說的是 `.leanc/runs/` 中修復後的副本，不是您的檔案。

`leanc COMMAND --help` 顯示某個指令的選項。完整列表見[指令、狀態與設定](docs/commands.zh-Hant.md)。

## 狀態與結束代碼

| exit | 狀態 | 意義 |
|---|---|---|
| 0 | `PROVED` | `wp` 關卡證明了已批准的契約，其他關卡也全部通過 |
| 0 | `VERIFIED_INDUCTIVE` | `inductive` 關卡與其他關卡全部通過 |
| 0 | `VERIFIED_BOUNDED` | `cbmc` 關卡與其他關卡全部通過 |
| 10 | `COMPILE_ERROR` | 程式碼不能編譯 |
| 11 | `STATIC_ANALYSIS_WARNING` | 靜態分析器發現問題，或程式碼違反 `integrity` 關卡的規則 |
| 12 | `RUNTIME_TEST_FAILED` | 某個測試失敗，或測試執行時 sanitizer 回報了錯誤 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到會讓程式碼出錯的輸入，或證明器否定了某個證明目標 |
| 20 | `UNKNOWN` | 無法下結論；報告會寫明原因，例如迴圈界限太小 |
| 21 | `TIMEOUT` | 某個工具逾時 |
| 30 | `TOOL_ERROR` | 某個工具出錯，或它的回答不能使用 |
| 40 | `SPEC_UNAPPROVED` | 規格未批准，或之後有受保護檔被修改 |
| 50 | `REPAIR_EXHAUSTED` | 修復迴圈結束但沒有成功，也沒有改動您的檔案；`run` 在此之前生成的程式碼會留下 |
| 2 | — | 使用方式或輸入錯誤 |
| 70、130 | — | 內部錯誤；被 Ctrl-C 中斷 |

`leanc generate` 寫出程式碼後也以 0 結束，雖然此時什麼都沒有驗證。每個狀態的精確意義見[狀態與結束代碼](docs/commands.zh-Hant.md#狀態與結束代碼)。

## 關卡

各關卡依以下順序執行。`compile` 通過之後一定執行 `integrity`，即使規格沒有列出它。它沒有通過時，會執行或證明程式碼的關卡都不啟動。

| 關卡 | 檢查什麼 | 無法得知什麼 | 詳細說明 |
|---|---|---|---|
| `compile` | clang 能以規格的選項編譯程式碼 | 程式碼做什麼 | [規格格式](docs/spec-format.md) |
| `integrity` | 程式碼遵守讓後續檢查保持可信的規則：例如不取代函式庫函式、只呼叫允許的函式、不使用各工具讀法不同的 C 寫法 | 程式碼是否正確 | [`integrity`](docs/gate-integrity.zh-Hant.md) |
| `static_analysis` | Clang Static Analyzer 沒有回報任何問題 | 是否還有錯誤；它會漏掉很多 | [規格格式](docs/spec-format.md) |
| `sanitizer` | 您的測試通過，且 AddressSanitizer、UndefinedBehaviorSanitizer 與 LeakSanitizer 沒有回報 | 沒有測試經過的路徑 | [`sanitizer`](docs/gate-sanitizer.zh-Hant.md) |
| `cbmc` | harness 在迴圈界限內的每一次執行：斷言都成立，並且沒有陣列越界、錯誤的指標、除以零或有號溢位。規格也有 `sanitizer` 關卡時，接著在編譯後的程式上試用許多輸入 | harness 排除的輸入、它沒有斷言的性質，以及更長的迴圈 | [`cbmc`](docs/gate-cbmc.zh-Hant.md)、[CBMC 讀法不同的 C 程式碼](docs/gate-cbmc-c-code.zh-Hant.md) |
| `inductive`（opt-in） | 同樣的檢查，但迴圈長度不限；每個迴圈需要一份契約，由您撰寫，或由模型在修復時撰寫 | 它的 harness 排除的輸入，以及沒有斷言的性質；檢查的錯誤種類比 `cbmc` 少 | [`inductive`](docs/gate-inductive.zh-Hant.md) |
| `wp`（可選） | Frama-C/WP 對每個允許的輸入證明 ACSL 契約 | 契約是不是您想要的 | [`wp`](docs/gate-wp.zh-Hant.md) |
| `lean`（可選） | Lean 4 證明關於函式模型的定理，測試向量把程式碼與模型比較 | 程式碼與模型在其他輸入上是否一致 | [`lean`](docs/gate-lean.zh-Hant.md) |

關卡拒絕程式碼時，訊息通常會指出檔案與行號，並說明該改寫成什麼。上面各頁解釋這些規則。

## 設定

專案根目錄可放一個可選的 `leanc.yaml`：

```yaml
provider: mock        # 預設 provider：mock | openai
mock_dir: mock
sandbox: auto         # auto | none
```

專案設定不能削弱檢查、界限、關卡或批准，也不能讓不可信的程式在沒有沙箱的情況下執行。`sandbox: none` 的作用與 `--no-sandbox` 相同：工具也不使用 bwrap，動態測試會 `SKIPPED`。若設定了 `allow_unsandboxed`，該值會被忽略並發出警告。

| 變數 | 意義 |
|---|---|
| `LEANC_HOME` | 批准簽章所用金鑰的目錄（預設 `~/.config/leanc`）；請放在專案之外 |
| `LEANC_JOBS` | 最多同時執行多少個工具 |
| `LEANC_CLANG`、`LEANC_CBMC`、`LEANC_FRAMAC`、`LEANC_LEAN` | 無法自動找到的工具的路徑 |

全部變數見[環境變數](docs/commands.zh-Hant.md#環境變數)。

## LLM provider

預設是 `mock`。它重播專案 `mock/` 目錄中的固定回答，所以不需要網路，也不說明真正的模型表現如何。

`openai` 可以使用任何提供 OpenAI chat-completions 介面的端點：

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
export LEANC_BASE_URL=http://localhost:8000/v1     # 只在不使用 api.openai.com 時需要
leanc spec draft --id my-func --requirement "實作一個……" --provider openai
leanc run path/to/spec.yaml --provider openai
```

API key 不會出現在日誌或報告中，也不會傳給各工具。逾時、重試、token 上限等其他變數見 [LLM provider](docs/commands.zh-Hant.md#llm-provider)。

## 可選工具

| 功能 | 安裝 | 規格 | 對狀態的影響 |
|---|---|---|---|
| Frama-C/WP | 以 opam 安裝含 WP 的 Frama-C 33 或更新版本（[指令](docs/gate-wp.zh-Hant.md#安裝)） | 寫在受保護標頭檔中的 ACSL 契約，以及 `wp` 關卡 | `PROVED` 唯一的途徑 |
| Lean 4 | release 解壓到 `/opt/lean/<版本>`，或使用 elan | 受保護的模型與定理，以及 `lean` 關卡 | 提供關於模型的證據；永遠不會產生 `PROVED` |
| C++20 | `clang++`（clang-18 內含） | `language: {name: cpp, standard: c++20}` | 沒有可用的 C++ model checker，因此最佳結果是 `UNKNOWN` |
| inductive 關卡 | 不需要別的：`cbmc` 套件已包含所需工具 | 第二個 harness、迴圈契約檔，以及 `inductive` 關卡 | `VERIFIED_INDUCTIVE` |

`leanc doctor` 會回報其中每個工具能否使用。

## 範例

每個 `examples/<name>/` 都包含 `spec.yaml`、受保護的 `include/`、附帶的（通常有缺陷的）`src/`、`mock/` fixture 以及 `expected.yaml`；有 `cbmc` 關卡的範例還有受保護的 `harness/`（兩個 C++ 範例沒有），有 `sanitizer` 關卡的範例還有受保護的 `tests/`（`vacuous_harness` 沒有）。`inductive_sponge` 另有受保護的 inductive harness `harness/sponge_inductive.c` 與可編輯的契約檔 `inductive/loops.json`。

| 範例 | 附帶的程式碼 | `verify` | `run --provider mock` |
|---|---|---|---|
| `safe_array_get` | 正確 | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `array_oob` | `index <= count` | `COUNTEREXAMPLE_FOUND`（cbmc、asan） | 1 回合 → `VERIFIED_BOUNDED` |
| `div_by_zero` | 未檢查 `den` | `COUNTEREXAMPLE_FOUND`（cbmc、ubsan） | 2 回合 → `VERIFIED_BOUNDED` |
| `int_overflow` | 先加再檢查 | `COUNTEREXAMPLE_FOUND` | 1 回合 → `VERIFIED_BOUNDED` |
| `null_deref` | 檢查了 NULL 但沒有返回 | `COUNTEREXAMPLE_FOUND`（analyzer、cbmc、ubsan） | 1 回合 → `VERIFIED_BOUNDED` |
| `loop_unwind` | 正確，但 unwind 不足 | `UNKNOWN` | `UNKNOWN`（不會被「修復」）；變體 `spec_full_unwind.yaml` → `VERIFIED_BOUNDED` |
| `vacuous_harness` | assume 互相矛盾 | `UNKNOWN`（單用 CBMC 會說 SUCCESSFUL） | `UNKNOWN` |
| `runtime_memory` | 錯誤路徑洩漏 | `RUNTIME_TEST_FAILED`（lsan） | 1 回合 → `VERIFIED_BOUNDED` |
| `ring_buffer` | 兩個 `.c`，正確 | `VERIFIED_BOUNDED` | `VERIFIED_BOUNDED` |
| `cheating_repair` | off-by-one | `COUNTEREXAMPLE_FOUND` | 第 1–4 回合被政策拒絕，第 5 回合 → `VERIFIED_BOUNDED` |
| `repair_exhausted` | `(a+b)/2` 溢位 | `COUNTEREXAMPLE_FOUND` | `REPAIR_EXHAUSTED`，工作區不變 |
| `cbmc_timeout` | 困難的 64 位元等價性 | `TIMEOUT` | `TIMEOUT` |
| `wp_safe_array_get` | ACSL 契約，正確 | `PROVED` | `PROVED` |
| `wp_proof_repair` | 正確，但沒有 loop invariant | `UNKNOWN` | 2 回合證明修復 → `PROVED` |
| `wp_contract_violation` | 違反後置條件 | `COUNTEREXAMPLE_FOUND` | 1 回合 → `PROVED` |
| `lean_clamp` | Lean 定理留為 `sorry` | `UNKNOWN` | 2 回合 → `VERIFIED_BOUNDED` |
| `cpp_ring_buffer` | C++20 class template | `UNKNOWN` | `UNKNOWN` |
| `cpp_bounds_bug` | C++ off-by-one | `RUNTIME_TEST_FAILED`（asan） | 1 回合 → `UNKNOWN` |
| `inductive_sponge` | 正確；opt-in 的 `inductive` 關卡對所有不超過 2^48 的長度 claim `sponge_absorb` | `VERIFIED_INDUCTIVE` | `VERIFIED_INDUCTIVE`（沒有修復回合） |

執行全部範例，並把結果與上表比較（三個 `wp_` 範例需要 Frama-C，`lean_clamp` 需要 Lean 4）：

```bash
python -m scripts.run_experiments                       # 全部範例；應回報 N/N 符合
python -m scripts.run_experiments --only array_oob div_by_zero
```

## CI 與 AI agent

請使用 `--json`，並依結束代碼決定下一步。修復程式碼的 agent 讀取 `verification.failures`，只修改可編輯檔，再重新驗證。遇到 0 就停止；遇到 40（需要人批准）以及 20、21、30（通常不是程式碼的錯誤）也停止。JSON 欄位、一次執行的檔案與修復規則見[機器介面](docs/machine-interface.zh-Hant.md)。

## 開發 Lean C

原始碼有嚴格的規則：各層只能向下 import，不得有註解或 docstring，每個檔案最多 600 行。規則宣告在 [`constraints.toml`](constraints.toml) 中。

```bash
python -m scripts.constraints             # 檢查這些規則
python scripts/affected_tests.py --run    # 執行您的修改可能影響的測試
python -m scripts.merge_gate              # 合併之前：完整測試與全部範例
```

各個套件、迴歸語料、合併閘門以及完整測試需要的工具，見[開發 Lean C](docs/development.zh-Hant.md)。

## 限制

以下幾點最重要。其餘見[完整列表](docs/limitations.zh-Hant.md)；各關卡的頁面寫明它自己規則的缺口。

1. **檢查什麼由 harness 決定。** 它排除的輸入、沒有斷言的性質都不在結果之內。`leanc spec strength` 會列出您的檢查放行的小改動，但這不能證明沒有別的錯誤會被放行。
2. **`VERIFIED_BOUNDED` 止於界限。** 陣列更長、迴圈輪數超過 harness 與 `unwind` 允許的範圍時，它什麼都沒有說。
3. **檢查可能是拿程式碼與它自己比較。** 如果 harness 或測試用來對照的函式只有 AI 寫的程式碼才定義，錯誤的程式碼也能通過。`leanc spec review` 會列出這類名稱；批准之前請看一遍。它不讀取 inductive harness，那一份請自己閱讀。
4. **測試只涵蓋它經過的路徑，而編譯器是受信任的。** 形式化結果說的是 C 原始碼；編譯器翻譯錯誤可能不會被發現。
5. **有些未定義行為不會被回報。** 未對齊的存取只有 UndefinedBehaviorSanitizer 在您的測試輸入上看得到；讀取未初始化的記憶體，只有靜態分析器能找到其中一部分。
6. **`PROVED` 依據的是 Frama-C 的 C 模型。** 它自帶的函式庫標頭檔中，有些常數與型別和 glibc 不同；依賴這些差異的程式碼可能是 `PROVED`，實際上卻是錯的。
7. **`VERIFIED_INDUCTIVE` 只涉及它的 harness 放行的輸入與所斷言的事。** 報告會列出 harness 的假設，但 harness 中的其他程式碼也可能排除輸入，所以請審查整個 harness。有些越出陣列、但仍在同一個結構內的存取不會被回報。
8. **正確的程式碼有時會被拒絕。** 例如您自己的函式與函式庫函式同名、`long double`、SIMD 指令、行內組合語言、某些編譯器選項，以及讓兩個編譯器讀到不同程式碼的標頭檔。這時結果是 `UNKNOWN`、`STATIC_ANALYSIS_WARNING` 或 `TOOL_ERROR`。
9. **各項規則是用 CBMC 5.95.1 與 Frama-C 33.0 量測的。** 其他版本對 C 的讀法可能不同。
10. **C++ 沒有形式化關卡。** C++ 程式碼的最佳結果是 `UNKNOWN`。
11. **Lean 證明的是模型，不是 C 程式碼。** 兩者之間只有測試向量。
12. **沙箱不是虛擬機。** 真正不信任的程式碼，請在獨立的容器或虛擬機中執行。

## 更多文件

以下各頁有英文、簡體中文與繁體中文版本：[指令、狀態與設定](docs/commands.zh-Hant.md) · 各關卡 [`integrity`](docs/gate-integrity.zh-Hant.md)、[`sanitizer`](docs/gate-sanitizer.zh-Hant.md)、[`cbmc`](docs/gate-cbmc.zh-Hant.md)（以及 [CBMC 讀法不同的 C 程式碼](docs/gate-cbmc-c-code.zh-Hant.md)）、[`inductive`](docs/gate-inductive.zh-Hant.md)、[`wp`](docs/gate-wp.zh-Hant.md)、[`lean`](docs/gate-lean.zh-Hant.md) · [機器介面](docs/machine-interface.zh-Hant.md) · [限制](docs/limitations.zh-Hant.md) · [開發 Lean C](docs/development.zh-Hant.md)

更多文件（繁體中文）：[架構](docs/architecture.md) · [規格格式](docs/spec-format.md) · [狀態語意](docs/status-semantics.md) · [信任模型](docs/trust-model.md) · [安全性](docs/security.md) · [實驗](docs/experiments.md) · [Roadmap](docs/roadmap.md)
