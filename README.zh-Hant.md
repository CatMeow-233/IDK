# Lean C

[English](README.md) · [简体中文](README.zh-Hans.md) · **繁體中文**

規格優先、由獨立驗證器裁決的 AI C17 程式碼生成（V2 另支援 C++20、Frama-C/WP、Lean 4）。研究原型。

程式碼由 AI 撰寫，但正確與否由獨立工具判斷：Clang、Clang Static Analyzer、ASan/UBSan/LSan、CBMC，以及可選的 CBMC 迴圈契約（opt-in 的 inductive profile）、Frama-C/WP 與 Lean 4。它們依據的是經人工批准並雜湊鎖定的規格。

```
需求 -> 規格草案（不受信任）-> 人工批准（雜湊鎖定、HMAC 簽章）
  -> 程式碼生成 -> 編譯 -> 完整性關卡 -> 靜態分析 -> sanitizer 測試
  -> CBMC ->（opt-in）inductive CBMC 迴圈契約 ->（V2）Frama-C/WP ->（V2，可選）Lean 4
  -> 反例 -> AI 修復（政策檢查，最多 N 回合）-> 重新驗證 -> JSON / Markdown 報告
```

目錄：[安裝](#安裝) · [快速開始](#快速開始) · [概念](#概念) · [指令](#指令) · [狀態與結束代碼](#狀態與結束代碼) · [關卡規則](#關卡規則) · [機器介面（AI agent / CI）](#機器介面ai-agent--ci) · [LLM provider](#llm-provider) · [設定](#設定) · [V2 工具](#v2-可選工具) · [範例](#範例) · [開發 Lean C](#開發-lean-c) · [限制](#限制)

---

## 安裝

需要 Linux 或 WSL2（以下指令以 Ubuntu 24.04 為例），以及 Python 3.11 以上。

```bash
sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap
pip install -e ".[dev]"          # 執行相依：pydantic、PyYAML；開發：pytest
leanc doctor                     # 實測 clang、分析器、sanitizers、gcc、CBMC、goto-cc、goto-instrument、llvm-dwarfdump、bwrap 沙箱與網路隔離、LLM 設定
```

`leanc doctor` 會實際執行每個工具，並為每項失敗的檢查給出修復方式；有必要的檢查失敗時以 exit 30 結束。加上 `--json` 可取得機器可讀輸出（`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`）。若 bubblewrap 沙箱不可用，sanitizer 測試會被略過，整體狀態最多只能是 `UNKNOWN`（見 [安全性](docs/security.md)）。

Ubuntu 24.04 的 `cbmc` 套件是 CBMC 5.95.1，並同時安裝 `goto-cc` 與 `goto-instrument`；只有 opt-in 的 `inductive` 關卡用到它們。doctor 中的 `goto-cc (inductive gate)`、`goto-instrument (inductive gate)` 與 `cbmc release pin (inductive gate)` 三列不是必要檢查，因此永遠不會造成 exit 30：它們回報這兩個工具是否找得到，以及 `cbmc`、`goto-cc`、`goto-instrument` 是否都輸出經過測試的版本標記 `(cbmc-5.95.1)`。否則 `inductive` 關卡為 `ERROR`。有界的 `cbmc` 關卡與 `wp` 關卡只在 CBMC 5.95.1 與 Frama-C 33.0 上量測過：換用其他版本時它們照常執行，也可以通過，但 `leanc doctor` 與報告的假設會寫明這一點。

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
| 專案根目錄 | 最近一個含 `leanc.yaml` 的上層目錄，否則為規格檔所在目錄；可用 `--project-root` 覆寫。`spec draft` 沒有規格檔，未指定 `--project-root` 時使用目前目錄 |
| 規格（`spec.yaml`） | 可信契約：目標簽名、契約、來源檔、編譯/分析/測試/CBMC 設定、必要 `gates`。格式見 [docs/spec-format.md](docs/spec-format.md) |
| 受保護檔 | 規格、`sources.headers`、`verification.harness`、`tests.driver`、`inductive.harness`，以及 V2 的 ACSL 標頭、Lean spec/vectors。生成與修復永遠不會寫入這些檔案 |
| 可編輯檔 | `sources.editable`，規格有相應區段時另有 `lean.proofs` 與 `inductive.contracts`：修復唯一能寫入的檔案（`generate` 只寫 `sources.editable`）。它們不計入批准的雜湊 |
| 批准 | `leanc spec approve` 把規格的語意雜湊與每個受保護檔的 SHA-256 綁進一筆紀錄，並用 `LEANC_HOME`（預設 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`）中的金鑰簽章。任何變更都會導致 `SPEC_UNAPPROVED`，直到重新批准為止，而且 `version` 必須遞增。回滾帳本會拒絕已被取代的批准 |
| 規格草案 | `leanc spec draft` 寫入 `drafts/<id>/`，並標記為 `provenance: ai-draft`。在人工審查並批准之前，它永遠不受信任 |
| 關卡（gate） | 一個驗證階段：`compile`、`integrity`（強制；在編譯關卡通過後執行）、`static_analysis`、`sanitizer`、`cbmc`、opt-in 的 `inductive`，V2 另有 `wp`、`lean`。必須每個必要關卡都執行且通過，才算成功 |
| 執行（run） | 每次 `generate` / `verify` / `repair` / `run` 都會建立 `.leanc/runs/<run_id>/`。`spec draft` 會建立 `.leanc/runs/draft-<UTC 時間戳>-<hex>/`，用來存放它的 `leanc.log` 以及真實 provider 的 `llm/` transcript；除非指令中止（見 exit 2），其中不會寫入 `run.json`，所以 `report latest` 會略過它。`spec strength` 同樣只建立 `.leanc/runs/strength-<UTC 時間戳>-<hex>/`，內含 `leanc.log` 和 `strength.json` |

給所有 agent 的規則：不得修改受保護檔，也不得代替人執行 `spec approve`。批准就是信任邊界。

已批准程式從可編輯程式碼取得的名稱。互動式 `spec approve` 的審查畫面和 `leanc spec review SPEC` 依連結層名稱（不含巨集、型別和檔案內區域名稱）列出函式與物件，依程式分三類列：已批准程式使用、連結進該程式的已批准檔案都沒有定義、且不是函式庫名稱的名稱，在該程式中只有可編輯程式碼（AI 撰寫的部分）能定義它們（另一個已批准程式可能自己定義同一名稱）；原生驅動程式只以非強定義形式定義的名稱（`nm` 類型不是強定義 `T`、`D`、`B`、`R`，不是區域字母，也不是未定義的 `U`、`w`、`v`：弱定義 `W`/`V`、common `C`、unique `u`、間接 `i`、絕對 `A`、未知字母），連結時可編輯程式碼中的定義可能取代驅動程式自己的定義，也可能與之衝突；以及 harness 在 harness 檔以外的檔案（通常是受保護標頭檔）中定義的名稱，可編輯程式碼也能編譯同一定義，CBMC 對兩者只保留一個函式本體（只有當該定義在兩者中含義相同時，cbmc 關卡才會通過）。目標函式總是第一列。已批准程式從這些名稱得到的，就是或可能是可編輯程式碼定義的內容：如果 harness 檢查 `crc_two(b) == crc32(0, b, 2)`，而 `crc32` 只在受保護標頭檔中宣告，那麼它可能比較的是可編輯程式碼與可編輯程式碼，結果仍可能是 `VERIFIED_BOUNDED`。（測試驅動程式與它自己的 `__attribute__((weak))` `crc32` 比較時不會如此：完整性關卡拒絕可編輯程式碼中的那個定義，見下方「驅動程式的定義」。）這個列表只用於顯示：它從不阻止批准，也不改變批准紀錄、帳本、`spec approve` 的 JSON 或任何驗證結果。列表完整只表示每個指定的程式都已依這些規則讀取，不表示可編輯程式碼沒有其他途徑進入已批准程式（見「限制」）。它在一個暫存副本（`/tmp/leanc-review-*`，結束後刪除）中計算；副本中有受保護檔，並在每個可編輯路徑（`sources.editable`、`lean.proofs` 和 `inductive.contracts`）放一個佔位檔，其第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。Lean C 從不開啟可編輯檔，沙箱內的工具只看得到副本、系統目錄和工具自身所在的目錄，因此只要專案不在這些目錄之內，可編輯檔的內容、是否存在、類型和大小既不影響列表，也不影響執行時間。以 `#include` 包含可編輯檔的已批准程式（也包括經由 `__has_include` 或包含搜尋順序）會在佔位檔上失敗，顯示為 `NOT READ`（「includes the editable file ...」）；內嵌組合語言中一般的組譯器 `.include` 也同樣失敗，但只是盡力而為：已批准程式中的內嵌組合語言仍可能不被發現地讀取檔案（`.incbin`、組譯器巨集）。harness 用 `cbmc --show-symbol-table` 讀取（其函式本體和初始化式用到、自身沒有本體也沒有初始化式的名稱，以及位置在 harness 檔之外的外部定義；harness 檔自身中的定義，包括暫定定義如 `int g;`，算作 harness 自己的定義，可編輯程式碼在另一位置定義該名稱時 cbmc 關卡以 `ERROR` 停止），每個原生驅動程式用 `clang -c`（sanitizer 建置的選項）和 `nm` 讀取。不論 `spec.gates` 如何，inductive harness 以外的每個指定程式都會被讀取；`spec.gates` 中沒有關卡使用的程式為 `NOT READ` 時，原因會說明這一點。inductive harness（`inductive.harness`）從不被讀取：它永遠是一列 `NOT READ`（工具欄為「not read by any tool」），所以有 `inductive` 區段的 C spec 的列表永遠不完整，`spec review` 對它 exit 30（C++ spec 不計算列表，結束碼為 0）；`inductive.harness` 與 `verification.harness` 是同一個檔案時，該檔案只作為有界 harness 讀取一次，inductive 那一列仍是 `NOT READ`，而只有 inductive harness 從可編輯程式碼取得的名稱不會列出；批准者必須閱讀該 harness 的文字。當可編輯程式碼可以定義某個名稱（不是 `main`、`nondet_*` 名稱、保留名稱，也不在 Lean C 的 C 函式庫清單中），且依完整性關卡的同一規則它不是函式庫名稱時，才會列出。無法讀取的程式（工具缺失、工具失敗、逾時、輸出無法解析、檔案缺失或讀取期間被修改、包含了可編輯檔）顯示為 `NOT READ` 並附原因，絕不顯示為空列表。每個工具步驟最多 30 秒，整個讀取最多 120 秒，與 `verification.timeout_s` 無關；未能及時讀取的程式為 `NOT READ`。工具啟動前，互動式 `spec approve`（以及文字模式的 `spec review`）向 stderr 輸出一行，說明這個上限。`spec approve --yes` 不執行任何工具，只多輸出一行，指向 `leanc spec review`。C++ 規格不計算這個列表。

## 指令

| 指令 | 作用 | 建立 run |
|---|---|---|
| `leanc doctor [--no-sandbox]` | 檢查工具鏈、沙箱與 LLM 設定（`--no-sandbox` 略過沙箱檢查） | 否 |
| `leanc init [DIR] [--template safe-array-get] [--force]` | 由範本建立專案 | 否 |
| `leanc spec draft --id ID (--requirement TEXT \| --requirement-file F) [--title T] [--force]` | 需求 → `drafts/<id>/` 中不受信任的草案（exit 40） | 僅日誌目錄 |
| `leanc spec approve SPEC --by NAME [--note N] [--yes]` | 人工批准（雜湊鎖定 + 簽章） | 否 |
| `leanc spec review SPEC` | 互動式 `spec approve` 的審查畫面，但不批准：規格雜湊、批准後的變更、受保護檔及其雜湊、已批准程式從可編輯程式碼取得的名稱（有已批准程式未被讀取時 exit 30；有 `inductive` 區段的 C spec 一律如此） | 否 |
| `leanc spec strength SPEC [--max-mutants N] [--time-budget SECONDS]` | 供審查者參考的證據，只支援 C 規格：小幅改動可編輯的 C 程式碼，列出已批准的測試、harness 或契約放行的改動程式（見下文）；原始碼必須已經通過 | 只有記錄目錄 |
| `leanc spec status SPEC` | 批准狀態、簽章有效性、批准後的變更（未批准時 exit 40） | 否 |
| `leanc spec show SPEC` | 正規化規格、雜湊、有效的 CBMC 檢查 | 否 |
| `leanc generate SPEC [--force]` | 為已批准的規格寫入 `sources.editable`（exit 0 表示已生成，**尚未**驗證；記錄的 `status` 是 `UNKNOWN`）。被政策拒絕的回答會連同違規項目送回模型，無法解析的回答連同解析錯誤重試一次：最多 3 次回答，重複的回答會結束生成 | 是 |
| `leanc verify SPEC` | 對目前的原始碼執行各驗證關卡 | 是 |
| `leanc repair SPEC [--max-rounds N] [--no-write]` | 先驗證，再進行反例驅動的修復迴圈（`--max-rounds`：0 到 20） | 是 |
| `leanc run SPEC [--regenerate] [--no-repair] [--max-rounds N] [--no-write]` | 規格檢查 → 生成（若不存在）→ 驗證 → 修復 → 再驗證 → 報告（`--max-rounds`：0 到 20） | 是 |
| `leanc report [RUN\|latest] [--format md\|json]` | 顯示某次執行的報告；以該次執行的狀態作為 exit code；若成功的執行之後檔案被修改，顯示 STALE 並回傳 20（JSON 輸出中為 `current_status`）；狀態為 `UNKNOWN`（已生成、尚未驗證）的 `generate` 執行回傳 0 | 否 |

共用選項：

| 選項 | 適用指令 | 作用 |
|---|---|---|
| `--json` | `report` 以外全部 | stdout 只輸出單一 JSON 物件，日誌寫到 stderr |
| `-v` | `report` 以外全部 | 詳細日誌寫到 stderr |
| `--project-root DIR` | spec、generate、verify、repair、run、report | 覆寫專案根目錄 |
| `--gates a,b` | spec strength、verify、repair、run | 只執行規格關卡的子集（結果最多 `UNKNOWN`）；對 `spec strength` 是判定改動程式的關卡 |
| `--fail-fast` | spec strength、verify、repair、run | 第一個未通過的關卡之後就停止 |
| `--timeout-scale X` | spec strength、verify、repair、run | 工具逾時乘以 X（0.01 到 100）；固定時限不隨之縮放，例如 WP smoke test 中每個 prover 的 2 秒與 4 秒 CPU 時間、工具版本探測 |
| `--no-sandbox` | spec strength、verify、repair、run | 不使用 bwrap；動態測試會 `SKIPPED`，結果最多 `UNKNOWN` |
| `--allow-unsandboxed` | spec strength、verify、repair、run | 危險：在沒有沙箱的情況下執行不可信的測試程式（只有這個旗標能這樣做，`leanc.yaml` 不行） |
| `--check-unapproved` | spec strength、verify、repair、run | 對未批准的規格執行關卡，結果僅供參考；狀態仍是 `SPEC_UNAPPROVED`（`spec strength` 沒有狀態，會寫明規格未批准） |
| `--provider mock\|openai`、`--mock-dir D`、`--llm-timeout S` | spec draft、generate、repair、run | 選擇 LLM |

`leanc spec strength` 給出已批准的檢查沒有發現的具體程式。它需要一份已經通過各判定關卡的實作，所以在生成之後使用；修改 harness、測試或契約後，也可以在重新批准之前加上 `--check-unapproved` 使用。每個改動程式與目前程式碼只在一個函式本體內有一處不同：換一個運算子、常數加一、`if` 恆假或恆真、`return 0`、去掉一條敘述或一個 `for` 條件，或者函式從第二次呼叫起立即返回。不能編譯的改動，以及最佳化後（`-O2`）目的檔與原程式相同的改動會被丟棄。其餘的先經過編譯與完整性關卡，再由判定關卡判定：規格中的 `sanitizer` 和 `cbmc`，或 `--gates` 指定的關卡。`inductive`（會同時加入 `cbmc`）、`wp`、`lean` 只有被指定時才執行，與較便宜的關卡同時指定時，只判定所有較便宜的關卡都通過的程式。改動程式依固定的偽隨機順序取用；最多驗證 `--max-mutants` 個（預設 40），超過 `--time-budget` 秒（預設 600）後不再開始新的，但不會中斷正在執行的那一個。`--fail-fast` 在第一個未通過的關卡之後略過該改動程式的其餘關卡：較快，但下面第二份列表會不完整。輸出寫明規格中沒有參與判定的關卡，以及沒有任何改動版本得到判定的已編譯函式（由巨集或標頭檔寫成、Lean C 認不出它在原始碼中的寫法（例如 `int (f)(void) {`）、它的每個改動都被丟棄或拒絕，或執行在輪到它之前就停止），統計每個判定關卡的結果，並列出：

- 存活者：每個判定關卡都通過這個改動程式；
- 某個形式化關卡（`cbmc`、`inductive`、`wp`）通過、但另一個關卡沒有通過的程式，例如只有測試發現的改動；
- 沒有形式化關卡通過、也沒有關卡否定的程式：逾時、工具錯誤，或契約不再得到證明。

存活者不一定是錯誤的程式：它的行為可能與原程式相同，也可能是已批准的文字沒有規定該行為。沒有存活者也不表示規格是完整的：只嘗試了這些小改動。此指令不改變任何判定、批准或專案檔案，無論結果如何都以 0 結束（目前原始碼沒有通過判定關卡、Lean C 認不出任何可改動的函式，或執行期間批准或可編輯 C 程式碼以外的所列檔案有變化時為 2；規格未批准時為 40）。

## 狀態與結束代碼

| exit | 狀態 | 意義 |
|---|---|---|
| 0 | `PROVED` | 必要的 `wp` 關卡證明了已批准的 ACSL 契約與所有 RTE 守衛（smoke test 無異常），且 WP 套用了每一項有語意影響的 `compile.flags` 以及建置的 `char` 有號性。這是 `PROVED` 唯一的來源 |
| 0 | `VERIFIED_INDUCTIVE` | opt-in：滿足 `VERIFIED_BOUNDED` 的全部條件，並且必要的 `inductive` 關卡通過。CBMC 以 DFCC 迴圈契約證明：受保護的 inductive harness 中照原樣撰寫的 `main()` 的每一次執行（每條路徑最多呼叫一次 claimed 函式，即 `inductive.functions` 中的函式），都滿足在該路徑上執行到的 harness 斷言，且只檢查強制檢查類別；每個帶契約的迴圈都以歸納法證明（進入時與一步之後的 invariant、assigns、decreases）；非 const 的 static 物件從任意值開始，記憶體配置總是成功。harness 的 `LEANC_ASSUME` 只是涵蓋狀態的上界（harness 的其他程式碼也會縮小它們，且不回報）；沒有被 claim 的函式與額外的 `verification.checks` 類別只有有界結果；已知缺口見[限制](#限制)。**永遠不會升級為 `PROVED`** |
| 0 | `VERIFIED_BOUNDED` | 對已批准的 harness 允許的輸入，在 unwind 界限內沒有違反；所有迴圈都已完全展開；harness 不是 vacuous。**永遠不會升級為 `PROVED`** |
| 10 | `COMPILE_ERROR` | 編譯錯誤（或在 `warnings_policy: block` 下出現警告） |
| 11 | `STATIC_ANALYSIS_WARNING` | 在 `policy: block` 下有分析器發現，或違反完整性關卡 |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer 回報、exit code 或輸出錯誤，或 Lean 測試向量不符 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到具體反例（真實的執行路徑，即使 unwind 不足也成立），或 Frama-C/WP 的證明器判定某個證明目標不成立（該失敗帶有目標的位置，但沒有輸入或路徑）。`inductive` 關卡永遠不會回報反例 |
| 20 | `UNKNOWN` | 無法下結論：unwind 不足、harness vacuous、關卡被略過、只跑關卡子集、沒有形式化關卡（C++）、目標未證明、WP 證明所依據的 `compile.flags` 或建置目標的 `char` 有號性未被 Frama-C 套用、`inductive` 關卡為 `INCONCLUSIVE`（迴圈沒有契約、迴圈契約被拒絕或未證明、性質未證明、探針不可達、函式未宣告）；另外，執行期間規格或所列檔案被修改而撤回的成功 |
| 21 | `TIMEOUT` | 必要工具逾時 |
| 30 | `TOOL_ERROR` | 工具崩潰或輸出無法解析，或 `inductive` 關卡為 `ERROR`（CBMC 工具不是經過測試的版本、違反 harness 規則或可信符號規則）；另外，已建立的 provider 在生成過程中出錯或生成的程式碼被拒絕時（`generate`、`run`），`run` 無法為生成建立 provider 時，以及需要修復但無法建立 provider 時（`repair`、`run`；驗證的判定保留在 `initial_status` / `verification.status`，原因在 `messages`），也是這個狀態 |
| 40 | `SPEC_UNAPPROVED` | 目前的規格與受保護檔沒有有效批准 |
| 50 | `REPAIR_EXHAUSTED` | 修復迴圈結束但沒有成功；修復迴圈不改動工作區 |
| 2 | — | 使用方式或輸入錯誤。若指令此前已建立執行目錄，該次執行會以狀態 `TOOL_ERROR` 記錄，`report` 對它回傳 30（`spec strength` 從不寫入執行記錄） |
| 70 | — | 內部錯誤（traceback 寫到 stderr） |
| 130 | — | 被中斷（Ctrl-C） |

「沒找到反例」不等於成功。逾時、工具錯誤、無法解析的結果、被略過的關卡，都不算成功。必要的 `inductive` 關卡未通過時，結果最好也只是 `UNKNOWN`；所有必要關卡都通過時，必要的 `wp` 關卡給出 `PROVED` 而不是 `VERIFIED_INDUCTIVE`。彙總規則見 [docs/status-semantics.md](docs/status-semantics.md)。

## 關卡規則

這些規則堵住了「關卡通過、但程式碼其實沒被真正檢查」的漏洞；仍未堵住的列在[限制](#限制)中。它們都不會把失敗變成成功。

| 規則 | 行為 |
|---|---|
| 完整性未通過 | `sanitizer`、`cbmc`、`inductive`、`wp`、`lean` 只在完整性關卡通過後執行，否則為 `SKIPPED`（報告原文：「never executed, model-checked or proved」）；`gates` 不含 `compile` 時同樣如此，因為完整性關卡在編譯關卡通過後才執行。`static_analysis` 照常執行。狀態取自完整性關卡：`FAIL` 得 `STATIC_ANALYSIS_WARNING`，`ERROR` 得 `TOOL_ERROR`，`TIMEOUT` 得 `TIMEOUT`；完整性關卡沒有執行時，狀態為 `UNKNOWN`。修復迴圈中，讓完整性通過的候選算作進展，即使隨後解鎖的關卡找到反例，前提是先前已執行的關卡（`compile`、`static_analysis`）沒有失去通過、也沒有新增失敗 |
| 堆疊框大小 | 完整性關卡以 `-fstack-usage` 編譯每個可編輯檔案（先以 `-include` 加入一個錨點函式，再加去掉警告控制後的 `compile.flags`，最後是 `-O0 -fno-lto -fembed-bitcode=off`），讀取 clang 寫出的堆疊框大小：超過 1 MiB 的堆疊框為 `STACK_FRAME_TOO_LARGE`，clang 標為 `dynamic` 的堆疊框（執行期才配置的堆疊：VLA、`alloca`、`_alloca`）為 `UNBOUNDED_STACK`。錨點讓 clang 為每個產生程式碼的檔案寫出堆疊用量檔；沒有寫出時（例如 `-emit-llvm`）或編譯的結束碼不是 0，完整性關卡為 `ERROR`。VLA / `alloca` 檢查（`UNBOUNDED_STACK`）以三種方式編譯每個檔案（與前面完全相同的命令不再重複執行，每種方式各自判定同一結果）。第一次帶上 `compile.flags`，失敗即關閉：只有每一行錯誤都是解析得出的 VLA / `alloca` 診斷時才算通過。第二次把 `compile.flags` 中的系統 include 選項（`-isystem`、`-idirafter`、`-iwithsysroot` 等）改成放在規格 include 目錄之後的 `-I`，保持它們在 `compile.flags` 中的順序，並去掉 `--system-header-prefix=`；`-idirafter` 的目錄因此會先於工具鏈自己的標頭被搜尋，所以這次執行可能在正式建置能編譯的情況下編譯不過。第三次不帶 `compile.flags`，與舊版相同，同樣失敗即關閉，所以只靠某個 `compile.flags` 項才能編譯的檔案會得到 `ERROR`：include 目錄請放在 `sources.include_dirs`，巨集請放在 `compile.defines`。只有第二次執行只增加違規而不會失敗：它編譯不過時，它輸出的 VLA / `alloca` 診斷仍算作違規，其他錯誤行被忽略；但它逾時或編譯器無法執行時仍然算數。因此系統 include 選項、module map 與強制引入標頭中的 pragma，都無法隱藏不帶它們時會被回報的 VLA，而編譯器自己的系統標頭（libstdc++）仍是系統標頭 |
| 三字元序列 | 可編輯的 C 程式碼中任何位置（包括註解與字串常值）出現三字元序列（`??/`、`??=` 等）即為 `TRIGRAPH`：clang 在 ISO C 模式（`-std=c17`）下以及 Frama-C（它的 gcc 以 `-std=c11` 執行）會替換三字元序列，CBMC 以 gcc 的 gnu 模式前處理則不會，所以註解結尾的 `??/` 只會對其中一方隱藏下一行。原始字串前綴（`R"`、`u8R"`、`LR"` 等）為 `TOOL_DIVERGENCE`：gcc 的 gnu 模式把它讀成原始字串常值，clang 在 C 中讀成識別字加字串。字串或字元常值帶 `L`、`u`、`U` 或 `u8` 前綴，在含 `cbmc` 或 `wp` 的規格中，出現在可編輯原始碼中，或出現在可編輯單元及其標頭檔行巨集展開之後，皆為 `TOOL_DIVERGENCE`；修復無法改動受保護標頭檔，因此那裡的這類發現會以 `REPAIR_EXHAUSTED` 結束。`cbmc` 與 `inductive` 關卡還會讀取各自的 `cbmc --preprocess` 文字：其中任何一行上帶前綴的常值，無論 linemarker 或 `#line` 指名哪個檔案（例如在 harness 中用 `L ## s` 拼接出的），皆為 `ERROR`（`TOOL_ERROR`）。原因：CBMC 對這類常值的解碼與 clang 不同（非 ASCII 原始位元組、`u8` 中大於 0x7f 的跳脫序列、`u` 常值中大於 U+FFFF 的字元不拆成代理對、`u'c'` 的型別）。`#elifdef` / `#elifndef`（C23）是 `TOOL_DIVERGENCE`：clang 與 CBMC 的 gcc 會處理它們，Frama-C 的 gcc `-std=c11` 不會。`__FILE__` 也是 `TOOL_DIVERGENCE`，因為 `-fmacro-prefix-map=` 只改變 clang 的值 |
| 型別選擇與隱藏呼叫 | 完整性關卡在可編輯程式碼中以及巨集展開之後（因此受保護標頭檔的巨集在可編輯程式碼使用處也會被抓到）拒絕：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type` 為 `TOOL_DIVERGENCE`（CBMC 5.95.1 與 clang 可能選擇不同的關聯：`long x` 時 `_Generic(x, long: 1, long long: 2)` 在 clang 下為 1、在 CBMC 下為 2）；`mode` 屬性為 `TOOL_DIVERGENCE`（CBMC 忽略它：`mode(QI)` 型別在原生建置中為 1 位元組，在 CBMC 中為 4 位元組）；`cleanup` 屬性為 `CONSTRUCTOR`（CBMC 與 Frama-C 都不會呼叫清理函式，所以其中的存取從未被檢查） |
| 外部符號（C） | 完整性關卡讀取每個可編輯單元的 clang AST（`-ast-dump=json`，使用編譯關卡的選項，去掉 `-save-temps`），以及 harness 和 inductive harness（各以語言標準與 CBMC 的 gnu 模式）、測試驅動程式（語言標準）和每個可編輯單元（CBMC 的 gnu 模式）前處理文字中的系統標頭部分。它還對受保護標頭檔宣告的名稱執行一次 gnu 模式的 clang 探測（`-undef -fno-gnu-keywords -fno-asm`，與 `compile.flags` 無關）。外部定義必須是目標函式，或受保護標頭檔在檔案作用域以外部連結宣告的函式或物件（巨集、`static` 或 `static inline` 輔助函式、結構成員、參數都不算）。它不得是函式庫名稱（目標函式也不例外），否則為 `SYMBOL_OVERRIDE`。使用函式庫名稱的目標函式有單獨的訊息：受信任的程式碼（harness、CBMC 的函式庫模型、系統標頭的 inline 函式）可能依這個名稱呼叫函式庫函式，這時就會執行可編輯的函式本體，所以修正方法是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名並重新核准（`leanc spec approve`）；只編輯可編輯檔案無法修正。目標函式是 `main`、`nondet_*` 名稱、保留名稱或在 Lean C 的 C 函式庫清單中（例如 `write`）時，以前就已被拒絕，仍然使用原來較短的訊息；修正方法同樣是改名。一個名稱是函式庫名稱（取第一個符合的理由），如果它在 Lean C 的 C 函式庫清單中、是 ISO C17 函式庫名稱、是 CBMC 5.95.1 有模型的函式或其模型內部定義並呼叫的函式（`pthread_mutex_cleanup`、`pthread_rwlock_cleanup`）、由 harness、inductive harness、測試驅動程式或可編輯單元的系統標頭宣告、是 clang 在該單元中或在 gnu 模式探測中認得的 C 函式庫內建函式，或者（最後）在固定的 glibc 2.39 清單中（glibc 標頭對 clang `-std=gnu17 -D_GNU_SOURCE`、gcc `-std=gnu17 -D_GNU_SOURCE` 或 clang `-std=gnu99 -D_XOPEN_SOURCE=600` 宣告的、或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱，由 `python -m scripts.glibc_names` 重新產生）。受保護標頭檔宣告的保留名稱（`__x`、`_X`）永遠不是專案 API：可編輯程式碼直接呼叫它為 `DANGEROUS_IMPORT`，但受保護標頭檔自己的巨集或 `static inline` 輔助函式仍然可以呼叫它（見下文）。匯入必須在允許清單中、由另一個可編輯檔案定義、由受保護標頭檔宣告且既不是函式庫名稱也不是保留名稱，或者只經由受保護標頭檔自己的巨集或 `static inline` 程式碼到達：對函式，標頭文字必須寫出 `name(`；對物件，該名稱不得在可編輯文字中任何地方被宣告。否則為 `DANGEROUS_IMPORT`。僅因受保護標頭檔把它宣告為專案 API 而被接受的名稱，以及受保護標頭檔自己的巨集或 `static inline` 程式碼呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），在沒有其他可編輯檔案定義它時，還必須由 spec 指定的每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義，即使 `gates` 不含建置該驅動程式的關卡，否則原生程式會從系統函式庫取得它；完整性關卡用 sanitizer 建置的編譯選項加 `-c`（去掉 `-save-temps`）編譯 spec 指定的每個原生驅動程式，並用 `nm` 讀取它的外部定義（弱定義和共用定義也算）；sanitizer 關卡與 Lean 向量連結這個目的檔。否則為 `DANGEROUS_IMPORT`，並有單獨的訊息：它指出宣告該名稱的標頭檔（或說明只有受保護標頭檔的程式碼呼叫該名稱）和缺少定義的驅動程式，首先建議在可編輯檔案中定義它（保留名稱除外），其次是在驅動程式中定義它（保留名稱還要在 harness 中定義）並重新核准；受保護標頭檔只給出原型的函式庫函式有單獨的訊息，它首先建議從受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫它，只有當這個名稱本應是專案函式時才建議改名。受保護標頭檔宣告了該名稱時，訊息會說明修正需要修改受保護檔案並重新核准（`leanc spec approve`）。clang 執行失敗或輸出無法讀取時為 `ERROR`，逾時為 `TIMEOUT`。可編輯程式碼定義了驗證 harness 也在不同檔案和行定義的函式或物件時，`cbmc` 關卡為 `ERROR`（`TOOL_ERROR`，結束碼 30） |
| 函式庫函式（C） | 可編輯程式碼可以呼叫 `abs`、`bzero`、`calloc`、`fprintf`、`fputs`、`free`、`labs`、`llabs`、`malloc`、`memcmp`、`memcpy`、`memmove`、`memset`、`printf`、`putchar`、`puts`、`realloc`、`strcat`、`strchr`、`strcmp`、`strcpy`、`strlen`、`strncat`、`strncmp`、`strncpy`、`strrchr`，並使用 `assert`、`errno`、`stdout` 和 `stderr`。`fputc`、`memchr`、`putc`、`strnlen`、`strstr` 也被接受，但 CBMC 5.95.1 沒有它們的函式本體，呼叫後 `cbmc` 關卡只會是 `INCONCLUSIVE`。其他函式庫函式被拒絕時，訊息會給出可行的做法：只從受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫它；CBMC 沒有模型時（`qsort`、`snprintf`、`strtoul`）還要在 harness 中定義它。這兩個檔案都要批准，因此該函式本體成為規格的一部分。`<ctype.h>` 的巨集（`isdigit` 等）在這樣的輔助函式中也會被拒絕，因為它們展開後存取 CBMC 沒有模型的字元表：請寫範圍比較。`_GNU_SOURCE` 之類的特性測試巨集要放在 `compile.defines`，不要寫在原始碼中。`T a[n][k]` 這樣的參數是 `UNBOUNDED_STACK`，CBMC 5.95.1 也會因此中止：請傳入一維指標和各個大小 |
| 快照時間 | Lean C 把原始碼複製到執行的 `snapshot/`，並給其中每個檔案各自不同的整秒修改時間。gcc（`cbmc --preprocess`、`goto-cc`、Frama-C）在之前開啟過的某個檔案大小相同、位元組相同（忽略開頭的 UTF-8 BOM）、秒數相同且已被標為 `#pragma once` 或被 `#import` 時，會略過該檔案；clang 則會進入。兩個副本若在同一秒寫入，第二個位元組相同的 `#pragma once` 標頭檔就只會對 CBMC 消失。在含 `cbmc` 或 `wp` 的規格中，integrity 會再次檢查這些時間：兩個快照檔案落在同一秒即為 `ERROR`（`TOOL_ERROR`）。每個列出的名稱都單獨複製，所以在專案中是同一檔案硬連結的兩個列出檔案，在任何規格中都是 integrity `ERROR`：透過這兩個名稱引入的 `#pragma once` 標頭檔，專案建置只進入一次，快照建置則進入兩次 |
| 自我迴圈（CBMC） | verify 與 vacuity 執行在 `--unwinding-assertions` 之後傳入 `--no-self-loops-to-assumptions`。沒有它時，CBMC 會把跳回自己的迴圈（`for (;;) {}`、`while (1);`、`L: goto L;`、`while (k > K) {}`）變成假設並丟棄到達它的路徑，於是在允許的輸入上原生會卡住的程式碼也會得到 `VERIFIED_BOUNDED`；有了它，這種迴圈會使展開斷言失敗（`INCONCLUSIVE`，狀態 `UNKNOWN`） |
| 只讀已批准檔案 | 只有當關卡所執行的已批准程式在沒有可編輯檔時仍然相同，關卡才會通過。每次執行都有一個只含受保護檔的 `approved/` 目錄。在 `cbmc` 與 `inductive` 關卡中，`cbmc --preprocess` 從該目錄再讀一次 harness，輸出的文字必須相同。在 `sanitizer` 關卡與 Lean 測試向量中，clang 在該目錄中以同一命令再編譯一次驅動程式，寫出的目的檔位元組必須相同；這涵蓋 `#include`、`__has_include`、引入搜尋順序、`.include` 與 `.incbin`（使用 `__TIME__` 的驅動程式以固定時鐘比較）。harness 或驅動程式進入可編輯檔，或以經過 `/proc` 或 `/dev` 的路徑進入任何檔案，都會被指名拒絕（harness 使用這樣的路徑時，`cbmc` 關卡的文字比對（見下文「程式文字」）先使結果為 `UNKNOWN`）。出現差異為 `ERROR`（`TOOL_ERROR`），超過時限為 `TIMEOUT`；測試失敗或反例仍照常回報，差異則以診斷（規則 `editable-dependence`）列在旁邊。編輯可編輯檔無法消除它，因此 `run` 與 `repair` 此時不呼叫 provider。有些誠實的專案會被拒絕：`#include` 可編輯原始檔的 harness 或驅動程式（unity 或白箱建置），以及文字取決於某個可編輯檔是否存在的已批准檔案；若要呼叫可編輯檔的函式，請在受保護標頭檔中宣告它，並去掉可編輯檔中的 `static`；已批准檔案所需的巨集、型別與表格請放進受保護標頭檔。沒有 bwrap 時，內嵌組合語言中指向專案或執行目錄的路徑不會被發現 |
| 驅動程式的定義（C，Linux） | 測試與 Lean 測試向量必須執行已批准驅動程式自己的函式與物件。可編輯程式碼定義了原生驅動程式以弱符號或 common 符號定義的名稱時，完整性關卡回報 `SYMBOL_OVERRIDE`，因為連結器會採用可編輯程式碼的定義；驅動程式中目標函式的弱替身也算。之後驅動程式的目的檔在連結時輸出 GNU ld 的連結對映，只有當驅動程式定義的每個外部名稱在程式中都位於它自己的區段與位移處，而且沒有連結器腳本參與時，`sanitizer` 關卡與 Lean 向量才會通過：`compile.flags` 中沒有 `-T` 選項，也沒有內容多於 `INPUT` 與 `GROUP` 的文字檔函式庫。連結器腳本可以改綁、清空或丟棄驅動程式或 sanitizer 執行期的定義，而連結對映不會全部顯示。其他情形為 `ERROR`（`TOOL_ERROR`）；測試失敗仍照常回報。結果在 `details["driver_bindings"]`；其中 `replaced` 是被 sanitizer 執行期或連結器自己取代的驅動程式定義（弱定義的 `xdr_int`、`_end`）：沒有測試因此失敗時關卡仍會通過。C++ 與 Linux 以外的系統顯示 `not checked`。Lean C 只讀取 GNU ld 的連結對映，所以由其他連結器連結的程式（`-fuse-ld=lld`，或 clang 自身預設使用其他連結器）在測試通過時結果為 `ERROR`。會被拒絕的誠實專案：驅動程式帶有本就要由可編輯程式碼取代的弱預設定義、標頭檔以 `-fcommon` 共用暫定定義的物件、選擇其他連結器的 spec，以及任何連結器腳本，包括只安排區段或只定義常數的腳本 |
| 共用定義（CBMC，C） | 受保護標頭檔可以定義具有外部連結的函式或物件，而 harness 與可編輯程式碼都會編譯它。CBMC 對所有單元只保留一個函式本體，原生測試驅動程式也可能綁定到可編輯程式碼的那一份。`cbmc` 關卡在每個單元的符號表中比較這類定義的型別與值，並追蹤它使用的檔案內區域名稱與型別；對兩個可編輯檔都定義的函式也是如此。出現差異，或其中一個檔案的其他程式碼也使用它所用的非 `const` 檔案內區域物件（或指向非 `const` 複合字面值的檔案內區域物件）時，關卡不會得到 `PASS`（`ERROR`，規則 `shared-definition-differs`，`details["shared_definition_problem"]`）；反例仍會回報。若可編輯檔輸出受保護標頭檔的 `inline` 函式，而其函式本體用到該檔案宣告的檔案內區域名稱或這樣的物件，完整性關卡回報 `SYMBOL_OVERRIDE`。標頭檔宣告的陣列沒有大小，而可編輯檔在引入該標頭檔之前就定義了它的大小，也算作差異；請在 `#include` 之後定義。在標頭檔中使用 `static inline` 可避免這兩種情形 |
| vacuity 建置（CBMC） | 在任何 CBMC 執行之前，每個可編輯原始檔與 harness 都在沒有 `-DLEANC_VACUITY_CHECK` 的情況下前處理一次（`cbmc --preprocess`，使用 `SOURCE_DATE_EPOCH` 設為執行開始時讀取的一次時鐘值，所以該次執行的所有 CBMC 文字有相同的 `__DATE__` 與 `__TIME__`，且 `__DATE__` 即建置日期；`__TIME__` 仍可能與編譯關卡相差兩者之間的秒數，而在編譯關卡之前跨越午夜的執行會得到兩個日期），之後若有 vacuity 執行，再在有該巨集的情況下前處理一次。文字寫入 `build/cbmc/verify/` 與 `build/cbmc/vacuity/`（`<path>.i`），verify、coverage 與 vacuity 執行只讀取這些檔案（含有 CBMC 可能讀法不同的列舉的單元則讀取「列舉運算元（CBMC）」一列所述的副本），所以不論 harness 從時鐘或檔案系統讀到什麼（例如對執行輸出使用 `__has_include`），每次執行檢查的都是比較過的文字。`cbmc --preprocess` 即使前處理器失敗也以 0 結束，所以 stderr 上的 `PREPROCESSING ERROR` 行（`#include` 了不存在的檔案、`#error`）、不是有效 UTF-8 的輸出（例如常值中的 Latin-1 位元組 `é`：`.i` 檔保存的位元組會與被編譯的原始檔不同）以及沒有原始檔本身 linemarker 的輸出，同樣是 `ERROR`（`TOOL_ERROR`）。CBMC 自帶的函式庫模型以 CBMC 的預設設定前處理：`compile.flags` 與 `compile.defines` 中的 `-D` 與 `-I` 只作用於專案的程式碼，所以模型看不到對它所檢查之巨集的 `-D`（例如 `MAP_UNINITIALIZED`，`mmap` 模型把它當作 0），也看不到 `-I` 用來取代系統標頭的標頭。把程式碼位置上的每個 `LEANC_REACH` 展開（同一行上的 `__CPROVER_assert(0, "leanc_reach:" "label")`，字串常值內的文字不算，經由 `.` 或 `->` 呼叫的也不算）替換為 `((void)0)` 之後，一個單元的兩份文字必須完全相同。否則關卡為 `ERROR`（`TOOL_ERROR`），且不啟動任何 CBMC 執行：直接或透過字串化探針依據 `LEANC_VACUITY_CHECK` 分支的 harness，會顯示到達探針的是另一個程式，而不是被驗證的程式。vacuity 文字中的每個這種位置，都需要在它的檔案、行與標籤上有一個屬於它自己的已回報探針（CBMC 丟棄的程式碼裡透過別名寫的探針不會被回報）；沒有的位置就是 vacuous harness（`INCONCLUSIVE`，狀態 `UNKNOWN`）。vacuity 執行只判定探針（以 `cbmc --show-properties` 列出、以 `--property` 選取），不會再證明一次其他斷言；清單無法讀取，或 CBMC 對某個選取的探針沒有給出結果或無法判定時為 `ERROR` |
| 未到達的程式碼（CBMC） | 該關卡通過時，一次 `cbmc --cover location` 執行會在驗證假設中列出沒有任何執行到達的程式碼：可編輯原始檔與 harness 檔中（至少）從未進入的函式與含有從未到達的程式碼的行。它從不改變判定。位於這種 harness 行上的斷言只是因為沒有執行去計算它才成立，而關卡仍會通過：這不是拒絕的理由，因為正確的函式可能從不走這條路徑（界限排除了所有錯誤時的 `if (rc != OK) assert(out == NULL)`），而證明某一行不可到達，CBMC 所需的時間可能超過整個驗證。必須到達的分支請放入 `LEANC_REACH`。列出的行也可能含有已到達的程式碼（寫在一行上的 `if (rc != OK) assert(out == NULL);`）。不會列出：阻斷所有路徑的假設之後的程式碼、沒有任何地方引用的 static 函式、帶有 `__CPROVER_HIDE` 標籤的函式、標頭檔中的斷言、`p` 從不成立的蘊含式 `assert(!p \|\| q)`。該執行的時限為 verify 執行所用的時間（至少 10 秒）；失敗或被中止時，報告寫明 `not determined`。`verification.coverage: true` 讓它使用完整時限，並加上覆蓋率表 |
| 進入的檔案（CBMC） | 對每個可編輯原始檔，該關卡還會以編譯關卡的選項（與 integrity 相同）加上 `-dI -H -fshow-skipped-includes` 執行 `clang -E`，於是 clang 會在文字中標出每條 include 指令，並列出每條指令解析到的檔案，包括因已引入而略過的檔案。該關卡依序把這些 include 與 `cbmc --preprocess` 文字進入的檔案（linemarker 旗標 1；只有 `<built-in>`、`<command line>` 與 `<command-line>` 不算檔案）比較。每個路徑都從快照（工具的工作目錄）解析；經由 `/proc` 或 `/dev` 的路徑（例如 `/proc/self/cwd/...`）無法依工具看到的方式解析，為 `ERROR`。快照中的檔案以專案路徑計入，其他檔案以完整路徑計入，位於快照、執行目錄與專案根目錄之外的系統標頭檔會被略去（clang 與 gcc 各帶一份）。clang 進入的每個檔案都必須是 CBMC 的 gcc 接下來進入的檔案。在 clang 因同一檔案已引入而略過的地方，gcc 可能會再次進入該標頭檔（gcc 按目錄查找 include guard）；只有當這次進入沒有輸出文字，且該單元的專案檔案中沒有 `??/` 或 `??=` 三字元組或原始字串常值（兩個前處理器的讀法不同）時，才略去這次進入。其他情況都在任何 CBMC 執行之前即為 `ERROR`（`TOOL_ERROR`）：改變 clang 所進入專案檔案的、CBMC 未收到的引入搜尋選項（`-iquote`、`-isystem`、`-idirafter`、`-F`、`-iprefix` / `-iwithprefix`、`-fms-compatibility` 等）、module map 或 gcc 略過的標頭檔，否則會讓 CBMC 檢查與 clang 編譯的不同的文字。只有在該單元的專案檔案都不自行寫入行標記時，工具的輸出才顯示它們讀了哪些檔案，因此這類檔案中的 `#line`、GNU linemarker 或 `??=` 三字元組為 `ERROR`。在含 `cbmc` 或 `wp` 的規格中，作為引入搜尋路徑的檔案（header map：clang 會讀取，gcc 會忽略）是 integrity `ERROR`。以 `<` 開頭或含控制字元的規格路徑會被拒絕，`compile.flags` 也不得含 `-working-directory`，因為該比較從工具的輸出讀取檔名。`inductive` 關卡需要 `cbmc`，並會再次前處理每個可編輯原始檔；其文字必須與 `cbmc` 關卡檢查過的文字（`build/cbmc/verify/`）逐位元組相同，否則為 `ERROR`，因為兩個關卡之間前處理器能看到的檔案可能已改變；由「列舉運算元（CBMC）」一列轉換的單元隨後編譯 `cbmc` 關卡轉換後的副本 |
| 程式文字（CBMC） | 該關卡隨後比較文字本身：對每個可編輯原始檔和 harness，比較 clang 的文字與 `cbmc --preprocess` 文字中屬於專案檔案的行。harness 由 `clang -E` 讀取一次，使用編譯選項、該標準的 gnu 變體、`-D__CPROVER__` 與 Lean C 的引入目錄，它進入的檔案也依上一行比較。記號相同即為一致；以下寫法視為相同：值與型別相同但寫法不同的數字（`2147483647` 與 `0x7fffffff`，兩個編譯器的 `DBL_MAX`）、glibc 的 `assert` 展開成的兩種形式，以及 `#pragma clang diagnostic` / `#pragma GCC diagnostic` 行。其他差異只有在 clang 把兩份文字編譯成相同的未最佳化 LLVM IR（帶 address、未定義行為與整數 sanitizer 的檢測程式碼）、且兩份文字都沒有寫出非 `static` 的 `inline` 函式（其函式本體不一定在 IR 中）或 `no_sanitize` 時才接受。若專案檔案定義或取消定義了一個巨集，而專案之外的標頭檔在其後讀取它（`<stdint.h>` 之前的 `__uint16_t`），也要求相同的 IR；`_GNU_SOURCE` 等特性測試巨集與 `NDEBUG` 除外。否則該關卡不能通過：結果是 `INCONCLUSIVE`（`UNKNOWN`，原因代碼 `project_text_differs`，列在 `details.project_text`），而反例仍是反例。常見原因是受保護標頭檔或 harness 檢測 `__clang__`、`__GNUC__`、`__STDC_VERSION__`、`__OPTIMIZE__`、`__CPROVER__` 或 `__has_include`，或含有三字元序列。`inductive` 關卡以同樣方式比較它的 harness，有差異時為 `ERROR` |
| 進入的檔案（WP） | Frama-C 以 `gcc -E -C` 前處理，其後依序是作為 `-I` 的 `sources.include_dirs` 與 Frama-C 自己的參數（機器模型、自帶的 libc、`compile.defines`），因此快照根目錄（`-I.`）與 Frama-C 的 libc 都不會先於專案的引入目錄被搜尋。Frama-C 會保留其前處理文字，該關卡對每個可編輯原始檔將其與 clang 的 include 紀錄比較，方式與 CBMC 相同，只是只比較快照中的檔案：Frama-C 以自帶的 libc 取代系統標頭檔，因此快照之外的檔案無法與 clang 的對應。該單元的專案檔案含 `#elifdef` 或 `#elifndef`（Frama-C 的 gcc `-std=c11` 會忽略它們）時為 `ERROR`。缺少文字或有任何差異時，在讀取證明結果之前即為 `ERROR`（`TOOL_ERROR`），例如 gcc 略過的標頭檔、與 Frama-C 的 libc 內部引入的標頭檔同名的專案標頭檔（`include/strings.h`，Frama-C 的 `string.h` 會引入它），或經由 `/proc` 或 `/dev` 的路徑。比較前先將兩個文字中的註解換成空白（gcc `-C` 會保留註解，註解中的一行可能看起來像 linemarker），且不合併以反斜線結尾的行。名稱以 `__fc_` 開頭的快照檔案（Frama-C 自身標頭檔的前綴，例如 `__fc_machdep.h`）為 `ERROR`，因為專案的引入目錄現在排在最前面。專案路徑含字母、數字與 `_ . / + - @ ,` 以外的字元（空格、引號或其他 shell 字元）時，在 Frama-C 執行之前即為 `ERROR`：Frama-C 會把其暫存目錄不加引號地傳給前處理命令。隨後 Frama-C 為註解處理重新詞法分析其前處理文字，並解析結果（保留下來的 `.pp` 檔）。ACSL 註解與 gcc `-dD` 巨集行以外的每一行都必須相同，否則該關卡為 `ERROR`：Frama-C 的這一步會把最後一個記號是反斜線的 `#define`，或位於行中間的 `#define`，當成巨集，並丟棄被併入其中的程式碼。註解的邊界依 Frama-C 的 C 剖析器讀取 `.pp` 的方式判定（`//@` 註解在其行尾結束，`/*@` 註解在第一個 `*/` 處結束），而不是依註解處理那一步的方式；未在本行結束的字串或字元常值為 `ERROR`：那一步會把 `//@` 註解中未閉合的引號延續到之後的程式碼行。|
| 程式文字與大小常數（WP） | 所有目標都已證明之後、重做 smoke test 之前，將每個可編輯原始檔與建置比較。`clang -E` 以編譯選項再讀取它一次，但以 Frama-C 的機器模型與 C 函式庫取代系統標頭檔，使函式庫巨集（`SIZE_MAX`、`assert`）的展開與 Frama-C 相同。專案檔案的記號必須與 Frama-C 所證明的文字相同，值與型別相同但寫法不同的數字除外；註解、gcc 的 `-dD` 巨集行與 Frama-C 的 `assert` 中的行號不參與比較。clang 為建置讀到的文字，必須與這次讀取在相同的專案行上有程式碼，並有相同的專案 `#define` 與 `#undef` 行，因此標頭檔按 C 函式庫選擇的分支（`__GLIBC__`、`__has_include`）也會被發現。兩次讀取使用不同的 C 函式庫，因此專案不得提供函式庫會讀取的名稱。下列情況都會被拒絕：專案巨集在引入用到該名稱的系統標頭檔之前被定義或取消定義，因為它可能改變函式庫型別（在 `<stdint.h>` 之前寫 `#define __UINT16_T unsigned char`），或經由 Frama-C 標頭檔中的註解改變函式庫函式的契約；`compile.defines` 中有這類標頭檔用到的名稱；專案巨集（無論在何處定義）被某個函式庫巨集用到（`#define SCHAR_MAX 3` 只對 Frama-C 改變 `CHAR_MAX`），或可由函式庫巨集拼接而成（`UINTMAX_C(W_)`）；宣告了函式庫巨集所用的保留名稱（區域的 `__fc_errno` 或 `__errno_location` 會對其中一個工具取代 `errno`）；以及 `#pragma pop_macro`，它在前處理文字中不留下任何一行。特性巨集與 `NDEBUG` 除外。專案檔案中的註解也必須一致：clang 以該處有效的巨集展開每條註解，結果必須與 Frama-C 解析到的註解相同，並位於程式碼中的同一位置。有差異時為 `ERROR`（`TOOL_ERROR`，附原因代碼 `project_text_differs`，列在 `details.project_text`）。接著按下面 CBMC 一列的方式核對所證明的專案程式碼中每個 `sizeof`、`_Alignof` 與 `offsetof`：clang 從建置的文字計算值，Frama-C 必須接受自己文字的一份副本，其中每個這樣的運算式都與它的值核對。Frama-C 算出不同的常數時為 `ERROR`（`constant-agreement` 診斷）：`sizeof(va_list)` 在 clang 中為 24、在 Frama-C 中為 8。其他判定都不經過這些步驟；含有 Frama-C 不套用的 `compile.flags` 的規格本來就不能是 `PROVED`，也不經過。不比較：ACSL 註解中的 `sizeof`、在 C 函式庫檢測下沒有自己宣告的單獨註解、在編譯器檢測下引入的系統標頭檔、函式庫巨集展開成的內容、函式庫型別的寬度與有無號、沒有以這些字詞寫出的大小 |
| smoke test（WP） | WP 的 smoke test 尋找矛盾的契約、死碼或死迴圈：prover 推出 `false`，或控制流永遠到不了該敘述（例如每個分支都返回的 `switch` 之後的 `return`），就是失敗，結果是 `UNKNOWN` 並指出該行。每個 smoke test 中每個 prover 有 2 秒。這是牆鐘時間，忙碌的機器會削弱它，因此所有目標都證明之後，Frama-C 會為每個列出的 prover 再跑一次，這時 prover 在每個 smoke test 中有 4 秒 CPU 時間，不論實際要等多久。每次 Frama-C 執行最多 `wp.timeout_s`。這時找到的矛盾與一般 smoke test 失敗一樣是 `UNKNOWN`；沒能及時完成的執行是 `TIMEOUT`；prover 當掉或記憶體不足是 `TOOL_ERROR`。所列 prover 在這些限制內都推不出的矛盾不會被發現 |
| `__CPROVER_` 名稱（CBMC） | verify 執行之後，前處理單元的 `cbmc --show-symbol-table`（若之後有 vacuity 執行則用 vacuity 單元，因為只在探針位置使用的名稱在 verify 單元中未被使用而被丟棄）中不能有位於原始檔裡、名稱以 `__CPROVER_` 開頭的符號（函式、參數、區域變數、全域變數、typedef；看基本名稱或最後一個 `::` 部分）。參數 `void (*__CPROVER_assert)(int, const char *)`、這種型別的區域變數或 `__CPROVER_assert` 的定義，會讓 `LEANC_REACH`、`LEANC_ASSUME` 與 Lean C 插入的檢查呼叫 harness 程式碼；這樣的程式為 `ERROR`（`TOOL_ERROR`）。歸納關卡對它兩個建置的連結後符號表套用同一規則。區塊範圍內重新宣告內建函式也會被拒絕 |
| CBMC 丟棄的字（CBMC） | CBMC 5.95.1 把 `__aligned`、`__aligned__`、`__cdecl__`、`__clrcall`、`__w64`、`_cdecl`、`_fastcall`、`_stdcall` 當作它會忽略的關鍵字，把 `__CPROVER_thread_local` 當作儲存類別關鍵字，而且不給任何訊息；clang 18 則把它們都編譯成普通名稱。對那八個被忽略的字實測：以這些字命名的結構欄位不會出現在 CBMC 分析的結構裡（`sizeof` 和其後的位移就與編譯出的程式不同），參數會失去名稱，沒有初始值的變數會消失，以這些字命名的 struct、union 或 enum 標籤會連同用它宣告的變數一起消失，以這些字命名的最後一個列舉常數會消失，`a + __w64 + b` 被讀成 `a + (+b)`。`typedef size_t __CPROVER_thread_local;` 會讓每個使用該 typedef 的宣告變成 `int`。其他量測過的用法是 CBMC 剖析錯誤（有初始值的變數、函式名稱、標號、帶值的列舉常數、名為 `__CPROVER_thread_local` 的欄位）。在 CBMC 分析任何東西之前，`cbmc` 關卡在 `cbmc --preprocess` 為每個單元（每個可編輯原始檔和 harness，連同它們含入的所有標頭檔，也包括 vacuity 文字）輸出的文字中，按完整識別字尋找這些字。命中即為 `cbmc-silent-word` 診斷，`cbmc` 為 `ERROR`（`TOOL_ERROR`）。尋找讀的是字元而不是 C 語彙單元，所以拼出這些字的字串常值、`#pragma` 行或檔名也會被拒絕：按 C 詞法略過常值的尋找，會漏掉 `__attribute__((note('??/'')))` 之後被丟棄的欄位，而 clang 和 CBMC 都把那段文字讀作程式碼（實測）。唯一的例外是作為屬性名稱的 `__aligned__`：緊接在 `__attribute__((` 或 `__attribute((` 的 `((` 之後，或在該清單中的逗號之後，並且它在清單中之前只有名稱、數字、逗號、圓括號、`*`、`+`、`-` 和空白，往回最多 256 個字元，而且該 `__attribute__` 所在行在它之前沒有 `#`（往回最多 4096 個字元）；系統標頭檔會這樣用。這裡的空白指空格、tab 或換行（在換頁、垂直定位或歸位字元之後，該名稱會被報告）；`__attribute__` 與它的兩個圓括號之間可以有空白，只要 `__attribute__` 的起點在清單之前最多 64 個字元。`#` 這個條件來自實測：`#pragma` 行可以以 `__attribute__((` 結尾，下一行名為 `__aligned__` 的欄位 clang 會保留，CBMC 會丟棄。`__cdecl`、`__fastcall`、`__stdcall`、`__thiscall`、`__vectorcall` 不在清單中：clang 18 和 CBMC 一樣會丟棄它們。清單已對照 CBMC C 掃描器的 281 個識別字形關鍵字（取自 CBMC 6.6.0 的原始碼；手邊沒有 5.95.1 的原始碼），每個字分別作為變數、參數、欄位和 typedef 名稱量測：除清單外，clang 保留為名稱而 CBMC 不給訊息就改掉的字只有嚴格 `-std` 下的 `asm`；gcc 會拒絕那段文字，`cbmc` 關卡隨之為 `INCONCLUSIVE`（對 harness 和受保護標頭檔中的 typedef 實測）。已知限制，本規則偵測不到（在可編輯原始檔及其標頭檔中，這些對齊差異由下面的記錄佈局比較拒絕；在 harness 中只比較程式文字寫出的大小）：CBMC 忽略不帶參數的對齊屬性（`__attribute__((__aligned__))` 或 `((aligned))`：clang 對齊到 16，CBMC 不對齊），它對其他對齊要求的讀法也與 clang 不同；實測：結構成員上參數是運算式而不是數字時會被忽略（`__aligned__(4 * 2)` 或 `aligned(4 * 2)`：clang 的 `sizeof` 是 16，CBMC 是 2），用作成員的 typedef 上的這種屬性和 `_Alignas(long)` 也一樣，而同一成員上有兩個對齊屬性時，CBMC 取最後一個，clang 取較大的；以及讓 clang 與 CBMC 讀到不同文字的已核准檔案（受保護標頭檔或 harness；本規則看不到，由程式文字比較拒絕），在受保護標頭檔中實測了兩種做法。三字元組：clang 的 ISO 模式會替換它們，CBMC 使用的 gcc 前置處理不會，所以在 `//??/` 之後兩者對哪些文字是程式碼看法不同；前置處理文字裡可以是一個真正的 `__aligned__` 屬性，而 clang 編譯的是同名欄位，同樣的分歧不用清單中的任何字也能造成假成功。`#pragma` 行裡的巨集：寫在 `#pragma redefine_extname a b` 之後的巨集，gcc 的前置處理會把它的展開結果當成程式碼印出，而 clang 和 gcc 作為編譯器都忽略這些多餘的語彙單元；只存在於那段輸出文字中的欄位不用清單中的任何字就是假成功，而這樣印在 `((__aligned__))` 之前的 `__attribute__`，會讓 clang 的同名欄位在本規則讀的文字裡變成真正的屬性（本規則不報告）。用 `__aligned__` 量測的兩種寫法關卡都不會通過：gcc 拒絕宣告中間的 pragma（`INCONCLUSIVE`），或 CBMC 無法剖析那段輸出文字；目前不知道任何用清單中的字而能通過的寫法 |
| 兩個前端讀法不同的字 | 適用於含 `cbmc` 或 `wp` 的規格。每一組都用 clang 18 與 CBMC 5.95.1 量測過；在有本規則之前，它們都能得到 `VERIFIED_BOUNDED`，而編譯出的程式有越界存取。clang 丟棄而 CBMC 保留為名稱的字：`_Nonnull`、`_Null_unspecified`、`_Nullable`、`_Nullable_result`、`__pascal`、`__regcall`、`__arm_streaming`、`__arm_streaming_compatible`、`__module_private__`（`long __pascal (slot);` 對 clang 是宣告 `slot`，對 CBMC 是宣告函式 `__pascal`）。型別：`_Float16`（CBMC 把 `+x` 提升為 `float`，並對每次運算捨入）、`_Float32x`、`_Float64x`、`_Float128x`、`__float80`、`__bf16`、`_Decimal32`、`_Decimal64`、`_Decimal128`，帶後綴 `f16`、`f32x`、`f64x`、`w`、`df`、`dd`、`dl` 的常數，`long double`（編譯出的程式用 80 位元 x87，CBMC 用 IEEE binary128：`1.0L + 0x1p-70L == 1.0L` 只在編譯出的程式中成立）連同它的 `L` 常數，`_Complex` 與虛數常數（對齊與乘積不同），以及系統標頭檔用這種型別宣告的名稱和帶這種型別的內建函式（`f32xsqrtf64`、`fabsl`、`strtold`、`conj`、`__builtin_fabsl`）。`long double` 的 `sizeof`、`_Alignof`、`_Alignas` 與 `max_align_t` 兩邊一致，仍可使用，`DBL_MAX`、`DBL_MIN`、`DBL_EPSILON`、`DBL_TRUE_MIN` 也一樣。型別選擇：`_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type`，以及 `__auto_type`（`__auto_type s = "abc";` 對 clang 是指標，對 CBMC 是陣列；用到它的 `<stdatomic.h>` 原子巨集不在此回報，但 clang 的標頭檔寫法不同，因此「程式文字（CBMC）」一列會拒絕它們）。說明工具能算出什麼的內建函式，在受保護標頭檔與 harness 中尋找（可編輯程式碼由完整性關卡的另一條規則拒絕）：`__builtin_constant_p`、`__builtin_object_size`。CBMC 忽略的屬性：`mode`（任何寫法都拒絕，雖然 CBMC 會採用 `mode(__DI__)` 之類的寫法）、`cleanup`、`ext_vector_type`、`address_space`、`matrix_type`、`ms_struct`。`__PRETTY_FUNCTION__`（對 clang 是整個簽章，對 CBMC 只是函式名稱），唯一例外是作為 glibc `__assert_fail` 的最後一個引數，`assert` 會放在那裡。屬性中圓括號不成對的字串或字元常值：CBMC 略過屬性時連引號內的括號也計數，所以 `annotate("))); return 3; ...")` 對 CBMC 是程式碼。在可編輯程式碼中（包括巨集展開之後），每一項都是 `TOOL_DIVERGENCE`（`integrity` 失敗，修復迴圈可以改寫程式碼）。在受保護標頭檔或 harness 中，則在 `cbmc --preprocess` 輸出的文字中尋找：`cbmc` 關卡為 `INCONCLUSIVE`（反例仍會報告；`details.front_end_words` 與 `front-end-word` 診斷給出檔案與行），`inductive` 關卡對其 harness 為 `ERROR`。系統標頭檔的文字不尋找。字串與字元常值會略過，但含有 `??` 或不成對引號的行除外；這種行上的屬性會被報告，因為它的結尾不確定。受保護標頭檔或 harness 中延伸到 `#pragma` 行的屬性也會被報告：CBMC 會計入該行的括號，clang 不會。偵測不到：某些運算式在 `typeof` 下的型別，即兩個運算元型別相同且比 `int` 窄的 `c ? a : b`（編譯出的程式中是 `int`，對 CBMC 是較窄的型別）、`(x, array)`（編譯出的程式中是指標，對 CBMC 是陣列）以及選中陣列的 `__builtin_choose_expr`（正好相反）；只有 `wp` 而沒有 `cbmc` 的規格的受保護標頭檔中的這些字；既不改變大小也不改變呼叫的屬性 |
| 記錄佈局（CBMC） | CBMC 5.95.1 對某些 struct 和 union 的佈局與 clang 不同。已測得的例子：`struct { unsigned short kind; union { char name[14]; unsigned int speed; } body; }`（CBMC 為 32 位元組，clang 為 20 位元組）、`unsigned int` 之前的一串 `unsigned char` 位元欄位（8 與 12 位元組）、不帶參數的對齊屬性和 `_Alignas(型別)`（CBMC 不套用）、在空堆疊上的 `#pragma pack(pop)`（clang 保留緊縮設定，CBMC 取消），以及 `compile.flags` 中 CBMC 不套用的佈局選項（`-fpack-struct`、`-fshort-enums`、`-mms-bitfields`）。依賴這類型別的 `sizeof`、`offsetof` 或 `_Alignof` 的程式碼，會依編譯後的程式所沒有的佈局被檢查。verify 執行之後，關卡對每個可編輯原始檔用 clang 編譯該單元（compile 關卡的選項，再加 `-g -gdwarf-5 -gno-split-dwarf -fno-debug-types-section -fstandalone-debug -fno-eliminate-unused-debug-types -fno-lto -fembed-bitcode=off`），並用 `llvm-dwarfdump --debug-info` 從目的檔的除錯資訊讀出每個 struct 和 union；同時從前處理單元的 `cbmc --show-symbol-table` 讀出同樣的記錄。在專案檔案中宣告的每個記錄都必須被兩個工具列出，且種類（struct 或 union）、成員名稱、大小、成員位移、成員大小、陣列元素大小和位元欄位位置相同。兩個工具對某個標籤各只列出一個記錄時，這兩個記錄只按標籤配對，不論宣告在哪裡。一個單元內同一標籤有多個記錄時（區塊作用域），每個記錄按其定義所在的行配對；若該行上同標籤的記錄不止它一個，它就必須與 CBMC 中該標籤的每個記錄一致。無名記錄按其定義所在的行配對：該行上兩個工具各只有一個無名記錄時，與該行的 CBMC 記錄比較；否則，該行上兩個工具各只有一個與它同種類、同成員名稱的無名記錄時，與那個 CBMC 記錄比較。CBMC 把成員相同的無名記錄合併為一個記錄，位置取第一個的宣告處，因此所在的行無法決定比較對象的無名記錄，會與兩個工具都列出的 typedef 名稱所指的記錄比較；沒有這種名稱時，若它是另一個記錄的按值成員，則視為已比較（那個記錄的比較涵蓋它的成員）；否則它必須與 CBMC 中同種類、同成員名稱的每個無名記錄一致。這種配對只有在除錯資訊列出單元定義的每個記錄時才可靠，而實際並非如此：clang 不為定義在運算式內（`sizeof(struct s { ... })`、`_Alignof`、`offsetof`、轉型、複合字面值）、參數列內，或它不產生程式碼的函式（單元從未呼叫的 `static` 或 `inline` 函式）內的記錄寫除錯條目；記錄位於運算式或轉型內、或位於只在死碼中被呼叫（`if (0) helper();`）的 `static` 函式內時，CBMC 會列出它，於是同標籤的另一個記錄、或同一行上成員名稱相同的另一個記錄，會被拿來代替它比較。因此關卡用 clang 再編譯該單元一次，選項相同、另加 `-Xclang -fdump-record-layouts-simple -Xclang -fdump-record-layouts-complete`，印出 clang 完成定義的每個記錄，並要求該清單與第一次編譯的除錯資訊一對一列出相同的記錄。清單出自獨立的一次編譯，是因為這兩個選項會改變 clang 編譯出的佈局：帶上它們，clang 在右大括號處就為記錄佈局，寫在大括號之後的屬性尚未套用（已測得：`struct { char c; int i; } __attribute__((packed))` 不帶這兩個選項為 5 位元組，帶上為 8 位元組），所以清單只讀名稱、種類與行號，不讀大小。對齊用探針結構（`struct { char lead; T member; }`）比較：在 `#pragma pack()` 之後把它們附加到兩個工具的前處理文字末尾；專案檔案在檔案作用域宣告的每個 struct、union、enum 標籤和每個完整物件型別的 typedef 各有一個，名稱出現在專案文字中的每個系統 struct 或 union 也各有一個。兩個工具都列出的系統記錄同樣比較；只有一個工具列出的系統記錄則忽略（clang 與 CBMC 讀取的編譯器自帶標頭檔不同：`<stdatomic.h>` 只對 clang 宣告 `struct atomic_flag`）。系統型別只有在專案文字寫出其名稱時才有對齊探針：`<pthread.h>` 的 `__pthread_unwind_buf_t` 在 clang 中對齊為 16、在 CBMC 中為 8，因此寫出該名稱的程式為 `ERROR`，只包含 `<pthread.h>` 的程式則不是。每個差異都是一條 `record-layout` 診斷。這個步驟只會拿掉「通過」：關卡原本會通過時改為 `ERROR`（`TOOL_ERROR`），摘要即佈局問題。同一次執行中 CBMC 找到的反例照常回報（`COUNTEREXAMPLE_FOUND`），因其他原因為 `INCONCLUSIVE` 的執行仍為 `INCONCLUSIVE`；此時佈局問題記在 `details["record_layout_problem"]`、一條備註以及（有差異時）診斷中。佈局有差異時，CBMC 是按它自己的佈局算出該反例的，編譯出的程式中未必會發生，與沒有本步驟時相同。同樣以 `ERROR` 取代通過：clang 的記錄佈局清單與其除錯資訊列出的記錄不相同的單元（定義在運算式內的 struct 或 union：`sizeof(struct { int a; char b; })`、`offsetof(struct { char c; long d; }, d)`、`&(struct { int x; int y; }){1, 2}`，或編譯期斷言巨集的 `sizeof(struct { int : -!!(e); })`；定義在參數列內的；定義在單元從未呼叫的 `static` 或 `inline` 函式內的，例如函式本體含有 `union { float f; unsigned u; } pun;` 而未被使用的 `static inline` 輔助函式；系統標頭檔也算：clang 的 intrinsics 標頭檔在 `static inline` 輔助函式內定義 `struct __loadu_pd` 這類記錄，因此包含 `<xmmintrin.h>` 或 `<emmintrin.h>` 的單元無法通過（已測得：呼叫 `_mm_add_epi32` 的單元沒有本步驟時通過關卡，有本步驟時為 `ERROR`），而包含 `<immintrin.h>` 的單元雖有同樣的記錄，有無本步驟都是 `INCONCLUSIVE`，因為 CBMC 把該標頭檔的輔助函式所呼叫的 `__builtin_ia32_*` 函式回報為未宣告；測過的 35 個 C 與 POSIX 標頭檔沒有這種記錄；clang 的清單不說明某個記錄為何沒有除錯條目，所以關卡無法把這些誠實的情況與 CBMC 會列出的情況分開；對別處定義的記錄使用複合字面值或轉型不受影響；還有 `-fblocks` 下的區塊指標型別，clang 會為它列出自己產生的描述記錄；這種程式原本就是 `INCONCLUSIVE`（關卡為檢查隱式 `int` 而執行的 `gcc -fsyntax-only` 不接受區塊語法，給出 `implicit-int-unchecked` 診斷），現在仍是 `INCONCLUSIVE`）、列出記錄的那次編譯失敗而一般編譯成功的單元（常數運算式依賴寫在右大括號之後的屬性：`struct wire { char kind; int length; } __attribute__((packed)); _Static_assert(sizeof(struct wire) == 5, "");` 在列出記錄的編譯中失敗，因為該記錄在那裡是 8 位元組；把屬性寫在標籤之前（`struct __attribute__((packed)) wire { ... }`）或使用 `#pragma pack` 則沒有這個影響）、前處理後的文字寫出 `__va_list_tag` 或 `__NSConstantString_tag` 的單元（這是 clang 自己宣告的兩個記錄的標籤；清單無法分辨程式以這種標籤定義的記錄與 clang 自己的記錄，沒有這條拒絕時，轉型內這樣的記錄會通過關卡；`<stdarg.h>` 與 `va_list` 不會寫出這兩個標籤）、只有一個工具列出的專案記錄（未使用的區域 struct、無名 struct 型別的未使用靜態物件）、本步驟無法歸屬到單一 CBMC 記錄的記錄（一個單元內同一標籤有兩個記錄，而其中一個的標籤寫在關鍵字的下一行：CBMC 回報關鍵字所在的行，clang 回報標籤所在的行；沒有 typedef 名稱、也不是按值成員的無名記錄，它與另一個同種類、同成員名稱的無名記錄同在一行，或該行沒有這樣的 CBMC 記錄，而且有另一種佈局的無名記錄與它成員名稱相同：例如在一張 `double value` 的查找表旁邊的第三張 `static const struct { const char *name; int value; } t[]`，或 `<stdlib.h>` 之後的 `struct { int quot; int rem; }`，因為 `div_t` 和 `ldiv_t` 的成員名稱相同，或巨集在同一行為幾個大小不同的型別 `T` 展開出的 `static struct { T value; int set; } name;`）、專案檔案中探針無法拼寫的型別名稱（含有字母、數字、底線以外的字元：`w$cell`）或 CBMC 所分析的文字中沒有的型別名稱、除錯資訊中的 `_Atomic` struct、union 或複數型別（作為成員、typedef、程式使用的物件或指標目標：clang 會把這類型別填充並對齊到無鎖大小，3 位元組的 struct 變成 4 位元組，CBMC 不會，而除錯資訊不記載填充後的大小；兩個工具佈局相同的 `_Atomic struct { int a; }` 同樣被拒絕）、`compile.flags` 中的 `-emit-llvm`（目的檔成為沒有除錯資訊節的 LLVM bitcode；`-flto` 和 `-fembed-bitcode` 只在這次編譯中被關閉）、會改寫除錯資訊中名稱的 `compile.flags`（`-fdebug-prefix-map=`、`-ffile-prefix-map=`、`-fdebug-compilation-dir=`、`-ffile-compilation-dir=`、`-gcodeview`）、clang 前處理文字中不符合「行號、可選的雙引號檔名（不含控制字元，跳脫只能是 `\\` 和 `\"`）、旗標數字」形狀的行標記、本步驟無法歸屬的除錯資訊（編譯目錄不是本次執行的快照、單元以另一個檔案命名、記錄位於沒有任何行標記提到的檔案、編譯前處理文字所得的記錄與編譯原始檔所得的不同、讀取器無法完整讀懂的輸出或佈局清單（記錄清單在某個條目中間結束，或缺少 clang 在每個 x86-64 單元中自己宣告的兩個記錄之一）、目的檔不是 64 位元 x86-64 ELF（`llvm-dwarfdump` 必須印出 `file format elf64-x86-64` 與 8 位元組的位址；`-m32` 與 `-m16` 產生 `elf32-i386`，而 CBMC 以 64 位元目標建模；這項判斷不使用記錄清單，因為原始碼中的字串可以在清單裡多寫出一個條目）、沒有目的檔）、CBMC 在探針文字上執行失敗（例如專案文字寫出只有 clang 的標頭檔才補全的型別），以及缺少 `llvm-dwarfdump`、其 LLVM 主版本與 clang 不同或讀不出 clang 的版本（用 `LEANC_LLVM_DWARFDUMP` 指定該程式）。本步驟的某次工具執行超過關卡的時間限制時，以 `TIMEOUT`（而不是 `ERROR`）取代通過。本步驟不比較：harness 單元；對變數要求的對齊（物件的 `__alignof__`）；區塊作用域記錄以及沒有 typedef 名稱的無名記錄的對齊（其大小與成員會比較）；在專案檔案中沒有檔案作用域名稱的型別（`va_list`、向量型別，以及只出現在運算式內、只出現在程式僅測量其大小的物件中、或只作為單元宣告但從未定義的函式的回傳型別（`sizeof(mk())`）的 `_Atomic` struct 型別）；被某個 `compile.flags` 項目改變大小、且沒有任何被比較的記錄或 typedef 帶有的型別（這樣的項目由 `compile.flags` 檢查拒絕）；受保護標頭檔只對 CBMC 宣告、且與另一個記錄同在一行的記錄（配對假設兩個工具讀到相同的宣告；上面的程式文字比較會拒絕這樣的單元）；大小、位移和對齊以外的任何差異。凡是程式文字寫出這些型別的大小或對齊之處，由下一列比較。`wp` 和 `lean` 關卡沒有這項檢查，且這項比較只在 Linux x86-64 上測量過 |
| 大小常數（CBMC） | 關卡原本會通過時，比較每個可編輯原始檔與 harness 中，專案檔案各行上每個 `sizeof`、`_Alignof`、`__alignof__` 與 `offsetof` 的值。clang 從它讀到的文字（見上面的「程式文字」）計算這些值；接著 clang 與 CBMC 都必須接受各自文字的一份副本，其中每個這樣的運算式都與它的值核對，CBMC 拿到的是 verify 執行所讀的文字。CBMC 算出不同的常數時為 `ERROR`（`TOOL_ERROR`，`constant-agreement` 診斷），訊息寫出該運算式、所在行與兩個值：`sizeof(va_list)` 在 clang 中為 24、在 CBMC 中為 8。即使該值沒有害處，程式仍被拒絕。除 `sizeof(va_list)` 外已測得：向量型別的 `_Alignof`、clang 會填充的 `_Atomic` struct 的 `sizeof`、運算元為 `char` 或 `short` 的 `sizeof(c ? a : b)`、`x` 不是常數時 Linux 核心 `__is_constexpr(x)` 中的 `sizeof`、函式的 `sizeof` 或 `__alignof__`、packed 成員或 CBMC 不套用其對齊屬性之變數的 `__alignof__`、使用 `-fshort-wchar` 時的 `sizeof(wchar_t)`。同為 `ERROR`：clang 算不出常數的運算式（harness 中變長陣列的大小，或 harness 中 `n` 為變數的 `offsetof(struct m, d[n])`）、只有 clang 能摺疊其下標的 `offsetof`（`const` 變數），以及含有這類運算式的單元中以 `leanc_constant` 開頭的專案名稱、或定義了列舉常數的 `assert` 條件（glibc 把條件寫兩次）。可編輯原始檔中下標為變數的 `offsetof` 不在此比較，列在 `details.constants`；其型別已由記錄佈局步驟（上一列）比較。出於其他原因的判定（反例、無法下結論的原因）都不經過本步驟，沒有寫出這類運算式的單元不需要額外執行。不比較：沒有以這些字詞寫出的大小（`va_list` 陣列兩個元素之間的距離：這樣的程式仍可能是 `VERIFIED_BOUNDED`）、系統標頭檔各行上的運算式、位於 CBMC 忽略之處的運算式，例如成員、typedef 或變數上的 `aligned(...)` 引數、`_Generic` 未選取的分支、範圍指示符的末端（CBMC 只把 `[0 ... 7] = v` 套用到元素 0：用到其餘元素的程式仍可能是 `VERIFIED_BOUNDED`），以及 `inductive` 關卡的 harness |
| 列舉運算元（CBMC） | CBMC 5.95.1 把每個列舉運算元都當作 `int` 計算；沒有負的列舉常數時，clang 與 gcc 使用 `unsigned int`。因此對第一個列舉常數，`mode - 1 >= 0` 在建置中為真，在 CBMC 中原本為假。如果一個列舉常數排在放不進 `int` 的列舉常數之後，CBMC 給它的型別也與 clang 不同（`enum { ALL = 0xFFFFFFFF, FIRST = 1 }`：`0 - FIRST < 0` 在 CBMC 中原本為假）。當一個單元（可編輯原始檔、harness、inductive harness）的文字含有 CBMC 可能讀法不同的列舉時，Lean C 讀取 clang 對該文字的語法樹，在每個列舉運算元和這類列舉常數的每次使用外加上到建置所用整數型別的轉換。CBMC 讀取轉換後的副本（`build/cbmc/verify_converted/`、`build/cbmc/vacuity_converted/`）。以 clang 未最佳化的程式碼做兩次比較來檢查副本：它必須與原文字產生相同的程式碼；把每個列舉型別都改為有號後，程式碼也必須相同。無法證明時關卡不能通過（`ERROR` 並帶 `enum-operands` 診斷，或 `TIMEOUT`）；反例仍會回報。記錄佈局、列舉、`compile.flags` 項目與大小常數同時使一次執行不能通過時，摘要會逐一列出。以下情況會被拒絕：列舉型別有一個 `int` 與 `unsigned int` 都放不下的列舉常數；列舉型別寫明了底層型別（`enum e : unsigned`）；兩個同名（tag 相同）的列舉型別正負號或大小不同；`-fshort-enums` 且使用了任何列舉型別；正負號會影響結果的列舉運算元出現在 `typeof`、`_Generic`、陣列大小、內建函式或行內組合語言中（請在該處轉換為 `unsigned int`）；對 `register` 列舉物件或與 `int` 等寬的列舉位元欄位使用 `<<=`、`>>=`，或使用以其他寬度計算的複合指定，例如 `+= 1L`（請寫 `x = x >> 1`）；排在放不進 `int` 的列舉常數之後的列舉常數被用作陣列大小或指定初始化的索引，或它的名稱還指別的東西（請先宣告放得進 `int` 的列舉常數）；以及 clang 無法編譯的文字。可選檢查看到的是建置的運算：`mode` 可以為 0 時 `unsigned-overflow` 會回報 `mode - 1`，`a` 可以小於 `b` 時會回報 `a - b`；`conversion` 會回報 `flags & ~FLAG`，因為 `~FLAG` 是負數；這與 `unsigned int` 運算元的情況相同。請寫 `(int)mode - 1`、`(int)a - (int)b` 和 `flags & ~(unsigned)FLAG`。對於轉換為列舉型別的值，CBMC 沒有 `conversion` 檢查。沒有列舉型別的單元不會啟動額外的編譯器，只定義小常數的列舉也不會 |
| 預先定義的巨集 | 僅適用於含 `cbmc` 或 `wp` 的規格。把 clang 在編譯關卡選項（`-std`、`compile.flags`、`compile.defines`）下預先定義的巨集，與 gcc 在各驗證器自身前處理方式下預先定義的巨集比較。CBMC：`-D__CPROVER__ -m64`、`-funsigned-char`、`-std=gnuNN`、它收到的 `-D` 定義，然後是它的 x86-64 定義（`__LP64__`、`__x86_64__` 等），順序與 CBMC 呼叫 gcc 時相同。Frama-C：`-undef -nostdinc` 加 machdep 的內建巨集（`frama-c -print-machdep-builtin-macros`，其中定義了 `unix` 與 `linux`）、`-D__FRAMAC__ -std=c11` 與 `compile.defines`。可編輯程式碼中用到取值不同的巨集即為 `TOOL_DIVERGENCE`。需要 `gcc`，`wp` 還需要 `frama-c`；缺少時完整性關卡為 `ERROR` |
| `compile.flags` | 每一項都是一個選項，值直接接在選項後面（`-Iinclude`、`-DNAME=1`、`-std=c17`、`-includepre.h`）。規格驗證拒絕輸入檔、`-` 與 `--`。完整性關卡會詢問 clang（`clang -### <項>`）某一項是否把下一項當作自己的值（`-I -Wno-such-dir`、`-iprefix -funsigned-char`）；這樣的項得 `TOOL_ERROR`，因為 CBMC 轉換與堆疊檢查把每一項都當作獨立選項讀取。另外拒絕：`-fsanitize*` / `-fno-sanitize*`（sanitizer 由 `tests.sanitizers` 決定），以及把參數交給內部工具或替換工具鏈的選項：`-X...`（`-Xclang`、`-Xanalyzer`、`-Xlinker` 等）、`--for-linker`、`-mllvm`、`-Wp,` / `-Wa,` / `-Wl,`、`--analyze...`、`@file`、`--config`、`-fplugin` / `-fpass-plugin`、`-ccc-*`、`-B` / `--prefix`、`--ld-path` / `-fuse-ld=<path>`、`-resource-dir` / `--resource-dir`、`--sysroot` / `-isysroot`、`-ivfsoverlay` / `-vfsoverlay`、`--gcc-toolchain` / `--gcc-install-dir`、`-nostdlib` / `--no-standard-libraries` / `-nodefaultlibs` / `-nostartfiles`、`--driver-mode`。改變前處理器輸出或在產生程式碼之前就停止的選項也會被拒絕，因為完整性關卡以 `compile.flags` 讀取前處理後的原始碼：`-E`、`-P` / `--no-line-commands`、`-C` / `-CC`、`-d*`（`-dM`、`-dD` 等）、`-M` / `-MM`、`-fdirectives-only`、`-frewrite-includes`、`-fuse-line-directives`、`-fkeep-system-includes`、`-fminimize-whitespace`、`-traditional-cpp`、`-fsyntax-only`、`-fdriver-only`；前處理輸出中沒有該檔案的 linemarker 時為 `ERROR`。改變 C 原始碼斷詞方式的選項也會被拒絕，因為 CBMC 以 gcc 的 gnu 模式（最高 gnu11）前處理，Frama-C 以 gcc 的 `-std=c11` 前處理：strict C89/C90（`-std=c89`、`-std=c90`、`-std=iso9899:1990`、`-std=iso9899:199409`、`-ansi`，它們沒有 `//` 註解）、C23（`-std=c23`、`-std=c2x`、`-std=gnu23`、`-std=gnu2x`，它們有數字分隔符），以及 `-fdigraphs` / `-fno-digraphs`。`-Wwrite-strings` 會被拒絕：clang 把它轉成 `-fconst-strings`，讓字串常值的型別變成 `const char[N]`，而沒有任何驗證器套用這一點。靜態分析收到其餘參數。CBMC 會收到 `-D`、`-I`、`-std=` / `--std=` 與 `-funsigned-char`（有號 `char` 是 CBMC 在 x86 上的預設），GCC 的長拼法（`--define-macro=`、`--undefine-macro=`、`--include-directory=`、`--unsigned-char`、`--signed-char`）也一樣，但絕不會收到 `NDEBUG`。`-U` 只能取消它之前的 `-D`（函式型巨集也一樣）；其他 `-U` 會被列為未套用。警告與 `-g` 參數沒有語意影響，但 `-Wdeprecated` / `-Wno-deprecated` 除外：它們在 C++ 中決定 `__DEPRECATED`，因此會保留給堆疊檢查。其餘參數列在假設「compile.flags not applied by CBMC」中，而且只有證明它們不改變 CBMC 所檢查的程式時，`cbmc` 關卡才會通過。至多改變預先定義巨集的選項（`-O2`、`-fPIC`、強化、連結）：有無這些選項時 `clang -E` 輸出的專案程式碼行必須相同，並且在有最佳化層級時專案程式碼行不得使用 `__builtin_constant_p`、`__builtin_object_size` 或放寬浮點運算的 pragma（`float_control`、`clang fp reassociate`）。影響會出現在 clang 未最佳化 LLVM IR 中的選項（`-march=`、`-mavx2`、`-ffreestanding`、`-fshort-enums`、`-mlong-double-64`、`-fmacro-prefix-map=`、`-isystem`、`-U` 等）：有無這些選項時每個可編輯單元的 IR 必須相同；它們啟用 FMA 指令時，IR 中也不得有 clang 可以融合的乘加（`-ffp-contract=off`）。其他選項（`-ffast-math`、`-Ofast`、`-ffp-contract=fast`、`-fshort-wchar`、`-fcommon`、`-L`、`-T`、Lean C 不認識的選項）一律拒絕。被拒絕的選項使原本通過的 `cbmc` 關卡改為 `INCONCLUSIVE`（`UNKNOWN`），並在摘要中指明；反例仍會回報。最後一類與強制引入只看規格就能判定：`spec approve` 與 `spec review` 會警告，`inductive` 關卡在建置前停止，`run` 與 `repair` 不呼叫任何 provider。其他類別中，如果第一次驗證已經拒絕某個選項，`run` 與 `repair` 也不會為修復呼叫 provider：除非修復後的程式碼不再依賴該選項，否則同樣無法通過驗證。強制引入（`-include`、`--include=`、`-include-pch`、`-imacros`、`--imacros`，列在 `details.compile_flags.forced_includes`）插入的文字由 clang 編譯而 CBMC 從未看到，因此同樣使原本通過的 `cbmc` 或 `inductive` 關卡改為 `INCONCLUSIVE`。對 WP 而言，每一項要麼被套用，要麼沒有語意影響（警告與 `-g` 參數，同上），要麼未被套用。只有當建置的 `char` 有號性與 Frama-C machdep 的相同（`x86_64` 上為有號）時，char 有號性才算被套用。建置的有號性取最後一個 char 有號性參數（`-fsigned-char`、`-fno-unsigned-char`、`--signed-char` 為有號），否則取 `clang <compile.flags> -dumpmachine` 輸出的建置目標的預設值：架構 `x86_64`、`i386`、`x32`（CBMC 使用的同一張表）為有號，其他架構視為未知是否有號。沒有 char 參數時，未知是否有號的目標（如 `aarch64-unknown-linux-gnu`）會加入未套用項 `(default char of build target ...)`；查詢失敗或無法解析的三元組無論參數如何都會加入 `(build target unknown: ...)`。最後一個 `-std=` / `--std=` 選擇 C11 或 C17（`c11`、`c1x`、`iso9899:2011`、`c17`、`c18`、`iso9899:2017`、`iso9899:2018`）時該參數被套用；它與 `language.standard` 一樣以「Frama-C preprocesses and parses the code as c11」揭露。`gnu*` 與其他標準不被套用。其餘各項都未被套用，包括 `-D`、`-U` 與 `-I`（Frama-C 只收到 `sources.include_dirs` 與 `compile.defines`）。未被套用的項列在「compile.flags not applied by Frama-C」中（`wp` 階段的 `details.compile_flags`）。只要有其中任何一項，證明就是 `wp` 關卡的 `INCONCLUSIVE`（`UNKNOWN`），絕不是 `PROVED`，而 Frama-C 模型下的結果保留在 `details.frama_c_model_verdict` 中。此時不會嘗試證明修復 |
| 無函式本體的函式（CBMC） | 允許：`nondet_*`、`__CPROVER*`、`__builtin_prefetch`、`__builtin_expect`。其他無函式本體的被呼叫函式會使 `cbmc` 無法通過：`<immintrin.h>` 背後的 SIMD builtin，以及完整性關卡允許、但 CBMC 沒有模型的 `memchr`、`strnlen`、`strstr`、`fputc`、`putc`。路徑中對名為 `return_value_<f>` 的變數（`f` 為這類函式；CBMC 存放呼叫回傳值的暫存變數，程式中同名的變數也算）有賦值的違規是 `unmodelled-callee` 診斷，不是反例，不論失敗的檢查是否依賴該值。這條規則看的是路徑而不是資料流：以 CBMC 5.95.1 實測的寫法中，只有捨棄回傳值的呼叫（`f();`）和把呼叫賦給與函式回傳型別相同的一般變數（`x = f();`）不寫入該暫存變數，單靠這樣的呼叫不會使違規變成診斷；宣告時初始化（`int a = f();`）、帶型別轉換的賦值、賦給成員、陣列元素或經指標賦值、用於運算式、作為引數以及 `return f();` 都會寫入。CBMC 自己針對這類函式回報的 `<caller>.no-body.<callee>` 屬性違規也是同一診斷。其他違規仍是反例。沒有反例時關卡為 `INCONCLUSIVE`（狀態 `UNKNOWN`）：把呼叫改寫成一般 C 才能得到判定 |
| 未宣告的函式（CBMC） | CBMC 把對未宣告函式的呼叫視為回傳 `int`，因此未宣告的 `nondet_*` 輸入只會取到轉換成呼叫端型別的 `int` 值。`function 'f' is not declared` 警告是 `undeclared-function` 診斷，會使 `cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`）；違規仍是反例（上一列「無函式本體的函式」列為診斷的除外：未宣告的函式若沒有函式本體，同樣適用上一列）。`leanc.h` 宣告了 `nondet_int`、`nondet_uint`、`nondet_long`、`nondet_ulong`、`nondet_llong`、`nondet_size_t`、`nondet_char`、`nondet_uchar`、`nondet_short`、`nondet_bool`、`nondet_int32_t`、`nondet_uint32_t`、`nondet_int64_t`、`nondet_uint64_t`：其他 `nondet_*` 請在 harness 中以明確的回傳型別宣告（例如 `unsigned long long nondet_ulonglong(void);`） |
| 隱式 int 宣告（CBMC） | CBMC 5.95.1 會默默接受沒有型別說明符的宣告（`extern nondet_wide();`、`static nondet_b();`、區域的 `const e = ...`、沒有型別的 K&R 參數），並把它當成 `int`，因此這樣的輸入只涵蓋 `int` 的值。`cbmc` 關卡對每個前處理後的單元（包括可編輯程式碼）執行 `gcc -fsyntax-only -Wimplicit-int -Wmissing-parameter-type`（使用 CBMC 前處理時的 gcc 標準）。每條帶 `[-Wimplicit-int]` 或 `[-Wmissing-parameter-type]` 標記的診斷都是 `implicit-int` 診斷（列在 `details.implicit_int`），會使 `cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`）；違規仍是反例（「無函式本體的函式」一列列為診斷的除外）。診斷 pragma 和系統標頭標記不能隱藏它。gcc 遇到語法錯誤會略過其後的內容，因此被驗證程式中任何帶原始碼位置的 gcc `error:` 同樣使 `cbmc` 無法通過：它是 `implicit-int-unchecked` 診斷，列在 `details.implicit_int_check.gcc_errors`。因此以下情況依設計為 `UNKNOWN`：harness 使用 gcc 不接受的 CBMC 專用語法（`__CPROVER_bool`、量詞、函式契約或迴圈契約）、沒有型別的 `_Alignas(T)`，以及 `-std=gnu89`/`-std=gnu90` 規格的程式碼或 harness 使用 gcc 的 gnu89 模式不接受的 C99 構造（如範本 harness 用到的 `for (size_t i = 0; ...)`，或 `restrict`）或隱式 int。gcc 缺失、當掉，或失敗時沒有帶原始碼位置的錯誤，為 `TOOL_ERROR`；gcc 逾時為 `TIMEOUT`。`inductive` 關卡對 inductive harness 的兩份前處理文字（有無 `-DLEANC_VACUITY_CHECK`）執行同樣的 gcc 檢查，而且是在 Lean C 向其中插入任何內容之前；在那裡，帶標記的診斷或帶原始碼位置的 gcc `error:` 都是 `ERROR`（`TOOL_ERROR`），所以 inductive harness 同樣不能使用 gcc 不接受的 CBMC 專用語法。兩個關卡中，只要 CBMC 建置把 `char` 當成無號，gcc 就會收到 `-funsigned-char`，因此關於 `char` 的 `_Static_assert` 在兩個工具中讀法相同。只報告 gcc 帶標記的行：只寫參數名稱而沒有型別的原型（`long f(x);`）只得到不帶標記的 gcc 警告，不會被報告。合法的顯式 `int nondet_x(void);` 仍只涵蓋 `int` 的值：harness 即規格 |
| 會指定的 harness 條件 | `assert(rc = E)` 與 `LEANC_ASSUME(n = 8)` 會改寫物件而不是比較它：`E` 非零時斷言永遠不會失敗，而假設把 `n` 固定為 8。harness 或任何不可編輯的標頭檔中出現這種條件時，`cbmc` 無法通過（`INCONCLUSIVE`，狀態 `UNKNOWN`，原因代碼 `harness_condition_assigns`；反例照常回報），在 inductive harness 中則是 `ERROR`。來源：上一列那次 gcc 執行的 `-Wparentheses`（任何直接當作真值使用的指定：`assert`、不加括號就傳遞引數的巨集、`if`、`while`、`for`）、CBMC 自己的警告，以及前處理文字中最外層運算子是 `=` 或複合指定的 `LEANC_ASSUME`、`__VERIFIER_assume`、`__CPROVER_assert`、`__CPROVER_precondition` 與 `__CPROVER_postcondition`。指定轉換為 `_Bool` 時 gcc 給出同一個警告，因此以下陳述式雖然不是條件也會被拒絕：`n` 為整數時的 `flag = n = 0` 與 `_Bool ok = n = 1`、回傳 `_Bool` 的函式中的 `return g = v;`、參數為 `_Bool` 時的 `need(n = 0)`。有意的指定只要自成一個陳述式，或明確比較其值，就能通過：`LEANC_ASSUME((x = nondet_int()) > 0)`、`assert((p = next(it)) != NULL)`、`flag = (n = 0) != 0`。不偵測：自帶括號的 `assert((rc = E))`、給引數加括號或取反的檢查巨集（`assert((c) && "msg")`、`if (!(c))`）、指定外面的型別轉換或逗號運算子、`assert(rc \|= 1)`、位於條件更內層的指定（`n == 8 && (n = 8)`）、`++` 與 `--`、參數不是 `_Bool` 的 helper 函式（`void check(int ok)` 與 `check(rc = E)`）、會寫入的 helper 函式、`__builtin_choose_expr` 之內對列舉物件的指定 |
| `#pragma CPROVER`（CBMC） | 不論 `#pragma CPROVER check push` 及其後的 `#pragma CPROVER check disable "bounds"` 出現在單元的什麼位置，CBMC 5.95.1 都會執行（前面沒有 push 的 disable 會讓它當掉）：受保護標頭檔中、harness 中、一行裡其他記號之後，甚至在它忽略的屬性內的兩個引號之間。此後的程式碼就不再做所指名的檢查。`cbmc` 關卡在任何 CBMC 執行之前，在 `cbmc --preprocess` 為每個單元（每個可編輯原始檔和 harness，包括 vacuity 文字）輸出的文字中尋找連續的 `#`、`pragma`、`CPROVER`（之間只允許 CBMC 接受的空白）。命中即為 `cprover-pragma` 診斷，`cbmc` 為 `ERROR`（`TOOL_ERROR`）。尋找時不略過字串常值，所以拼出該 pragma 的常值也會被拒絕；harness 也不能為自己的程式碼使用該 pragma：harness 含入可編輯檔案時，CBMC 可能保留 harness 那份函式副本。`leanc spec review` 和 `spec approve` 以同樣方式讀取 harness，所以帶有該 pragma 的 harness 會顯示為 `NOT READ` |
| CBMC 前處理選項（CBMC） | `cbmc --preprocess` 會把它的選項（`-I`、`-D`、原始檔路徑）交給 shell 命令列，所以其中某些字元可以改變該命令，使 CBMC 檢查的文字與 clang 編譯的不同。`cbmc` 與 `inductive` 關卡每次執行 `cbmc --preprocess` 之前，每個參數都只能由字母與數字（任何文字系統，含其組合符號）、`_ @ % + = : , . / - ~` 和空格字元（不含 tab 與換行）組成，且不能以 `~` 或空格開頭。這涵蓋 `compile.defines`、`compile.flags` 中的 `-D` 與 `-I`、`sources.include_dirs`、原始檔與 harness 的路徑，以及 Lean C 自己的 include 目錄。出現其他字元時不對該單元執行 CBMC，該關卡為 `ERROR`（`TOOL_ERROR`）；`cbmc` 關卡另給 `cbmc-shell-text` 診斷，`inductive` 關卡只在摘要中指出該參數（只有 inductive harness 的路徑含有這種字元時，拒絕的是 `inductive` 關卡），`leanc spec review` 和 `spec approve` 則把 harness 顯示為 `NOT READ`。代價：`LIMIT=(4 * 2)`、`AREA=2*3`、`SQUARE(x)=((x) * (x))` 這類值，雖然 CBMC 目前讀得正確，也會被拒絕；請寫成 `LIMIT=8`，或在受保護標頭檔中 `#define` 該巨集；路徑則請重新命名檔案或目錄，若是 Lean C 自己的路徑則請移動 Lean C |
| CBMC 內部錯誤 | 不變式違規報告為 `TOOL_ERROR`（「CBMC internal error」），並附上 File/Condition/Reason 摘錄，而不是記憶體不足提示 |
| 契約安全檢查 | `contract.safety` 中的檢查會加入 CBMC 的性質檢查；規格雜湊不變 |
| sanitizer 建置 | 測試、所有權追蹤和 Lean 向量的建置都在 `compile.flags` 之後加上 `-fno-builtin -fno-optimize-sibling-calls`，這樣 clang `-O1` 無法刪除未使用的配置（`malloc`、`strdup`、`aligned_alloc`、C++ `new`），也無法刪除包裝函式的堆疊框 |
| 記憶體檢查的侷限 | `limitations` 列出洩漏檢查看不到的部分；只有關卡得出判定（`PASS` 或 `FAIL`）的檢查才算數。LeakSanitizer 只回報不可達的區塊。沒有 CBMC `memory-leak` 判定時，只在測試路徑上檢查洩漏。CBMC 不檢查對齊、嚴格別名、`restrict`，也不檢查同一配置內子物件之間的溢位 |
| `inductive` 關卡（opt-in） | 在 `cbmc` 之後執行，前提是規格的 `gates` 列出 `inductive`；此時規格驗證器要求有 `inductive` 區段、`cbmc` 關卡以及 `verification.malloc_may_fail: false`。與 `cbmc`、`wp`、`lean` 一樣，它只在完整性關卡通過、並且受保護檔再次與批准比對之後執行。它需要 `cbmc`、`goto-cc` 與 `goto-instrument`（`LEANC_CBMC`、`LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT`），三者的版本行都恰好有一個 `(cbmc-X.Y.Z)` 標記，且都是同一個經過測試的版本（只有 5.95.1），`goto-cc` 必須以 gcc 身分執行（`gcc (goto-cc ...`）；否則為 `ERROR`。該關卡的每次工具執行（前處理、goto-cc、goto-instrument、兩次 CBMC 執行以及其間的性質清單）都受 `verification.timeout_s` × `--timeout-scale` 與 `verification.memory_mb` 限制；逾時就是 `TIMEOUT`，永遠不是部分通過。目標函式必須被 claim，這可能使關卡變慢（`examples/inductive_sponge`：verify 執行約 35 秒 CPU 時間，vacuity 執行約 11 秒） |
| inductive harness | `inductive.harness` 受保護。它的 `main()`（只定義一次，且在該檔案中）以 `LEANC_ASSUME` 在任意狀態上假設狀態不變量，直接呼叫 claimed 函式，在呼叫之後斷言，並至少含有一個 `LEANC_REACH`。Lean C 對自己的副本插樁，以下每一項都是 `ERROR`：某條路徑在 harness 的一次 claimed 呼叫之後又到達第二次 claimed 呼叫（由插入的斷言逐路徑檢查，因此沒有 claimed 函式會從另一個函式的結束狀態開始）；在 claimed 呼叫之後出現 `LEANC_ASSUME` 或 `__VERIFIER_assume`（同一函式內靜態檢查，並逐路徑檢查），或在假設中呼叫 claimed 函式；出現字串 `__VERIFIER_assume` 或 `__CPROVER_assume`（以 asm label 或 alias 屬性給函式取這個名稱）；claimed 函式以直接呼叫以外的方式使用，或從未被呼叫；在函式本體中參考 `main`；在進入 claimed 函式之前執行了可編輯原始碼中的任何函式（假設中的可編輯 predicate、setup 呼叫、claimed 呼叫的引數：每個可編輯函式都會被插入入口檢查）；`main()` 中除了唯一一個位於最後的頂層 `return` 以外的 `return`，或 `main()` 中的 `goto`；`main()` 中從最後一個 `LEANC_ASSUME`（沒有就從開頭）到第一次 claimed 呼叫結束之間的 `=`、複合指定、`++` 或 `--`，一般宣告 `T x = ...;` 的 `=` 除外；harness 翻譯單元或其標頭中使用 `exit`、`abort`、`_Exit`、`quick_exit`、`longjmp`、`raise`、`err`、`errx`、`verr`、`verrx` 或其他會結束或跳出路徑的名稱，即使只是作為函式指標值；harness 翻譯單元或其標頭中任何被 gcc 標記為沒有型別說明符的宣告，或 gcc 無法剖析的文字（隱式 int 那一列的 gcc 檢查）；會指定的條件（見該列）；harness 翻譯單元或其標頭中出現 CBMC 專用詞表中的詞（見 inductive 建置一列）；`leanc_` 名稱；讀取 inductive 執行會保留其初始值的可編輯物件（const，或含 const 成分）；`#include` 可編輯原始檔；有無 `-DLEANC_VACUITY_CHECK` 的兩次前處理結果除 `LEANC_REACH` 展開外還有差異。不偵測：harness 的其他程式碼也會縮小涵蓋的狀態（宣告的初始值、最後一個 `LEANC_ASSUME` 之前的寫入、第一次 claimed 呼叫之後的寫入、包住斷言的分支、helper 函式；除 `__CPROVER_assume` 外，對 CBMC 內建函式的呼叫不會被列為假設，而 `__CPROVER_allocated_memory(0, 4096)` 會讓 CBMC 接受空指標解參考，這是在單一檔案上測得的），因此批准者必須審查整個 harness |
| inductive 建置 | 該關卡只處理每個可編輯單元、harness（有無 `-DLEANC_VACUITY_CHECK` 各一次）及其複製模型的 `cbmc --preprocess` 輸出（`SOURCE_DATE_EPOCH` 與有界關卡相同）；stderr 上的 `PREPROCESSING ERROR` 行、不是有效 UTF-8 的輸出以及沒有該單元本身 linemarker 的輸出都是 `ERROR`。`inductive.contracts` 中的子句必須通過嚴格的文法（不允許呼叫、指定、`++` / `--`、`?:`、逗號、取址、`sizeof`、量詞，也不允許 `sources.editable` 中定義的巨集名或 `NULL`、`INT_MAX` 等標準巨集名；見 [docs/spec-format.md](docs/spec-format.md)），只有其完全加括號的呈現結果會被插入，位置是契約所在行上寫出的那一個帶 `{` 迴圈本體的 `for` / `while` 迴圈。其他位置，或無法編譯的子句（例如受保護標頭中的巨集名，在那裡不會被展開），都是 `contract_rejected`（`INCONCLUSIVE`）。`goto-cc --verbosity 2` 先編譯可信單元（複製模型，然後是 harness），再編譯可編輯單元。連結各單元之前，Lean C 讀取每個單元單獨編譯後的符號表：可信單元（複製模型、harness 及其包含的標頭）與可編輯單元都定義的函式或物件為 `ERROR`，其中一個定義是 `static` 時、兩者來自同一標頭行時也一樣，因為 goto-cc 對每個名稱只保留一個定義且不輸出任何訊息（請為可編輯的那個改名，或不要把該定義放在雙方都會編譯的內容中；受保護標頭中定義、且 harness 與可編輯原始檔都包含的 C99 `inline` 函式會因此被拒絕，即使可編輯原始檔帶有它的 `extern inline` 宣告）。每個單元的符號表會先被檢查：定義位置不指向任何檔案的函式或物件（只有 `#line 1 "<reference>"` 這樣的行指示才會把定義放在那裡）為 `ERROR`，除非它是 CBMC 5.95.1 自己定義的 28 個物件之一；位於這種位置、名稱帶 `__CPROVER_` 前綴的參數或區域變數也是 `ERROR`，因為把名稱綁定到單元的檢查和拒絕宣告 `__CPROVER_` 名稱的檢查都是依檔案讀取符號的。基於同樣的原因，在編譯任何內容之前還會檢查每個可編輯單元和 harness 的前處理文字：位於名稱為空、或以 `<` 或反斜線開頭的行標記之下的文字，以及任何不是位於前處理器所寫的行標記、`#pragma` 或 `#ident` 行開頭的 `#`，都是 `ERROR`（CBMC 5.95.1 還接受前面有空白、位於行中間、或帶 `line` 字樣的行標記；在這種位置重新宣告內建函式，例如在 `#line 1 "<built-in-additions>"` 之後寫 `void __CPROVER_havoc_slice(void *, unsigned char);`，會改變 CBMC 轉換其呼叫引數的方式，而任何符號檢查都看不到它）。該文字中的 `#pragma CPROVER` 行同樣是 `ERROR`，不論它來自哪裡（前處理器會把 `_Pragma` 運算子寫成這樣的行）：受保護標頭檔中的 `#pragma CPROVER check push` 加 `#pragma CPROVER check disable "bounds"` 會讓 CBMC 對包含它的每個單元的其餘部分關閉邊界檢查，而完整性關卡的 pragma 規則只讀可編輯程式碼。在編譯任何內容之前，每個可編輯單元和 harness 的前處理文字（包括標頭，不含字面值）不得含有 CBMC 5.95.1 讀作關鍵字或不帶任何訊息地丟棄、而 gcc 與 clang 讀作一般名稱的詞：`__CPROVER_` 關鍵字（`__CPROVER_thread_local`、`__CPROVER_bool` 等）、`__declspec`、`_declspec`、`__offsetof__`、單獨的 `offsetof`、`__cdecl`、`__cdecl__`、`_cdecl`、`__stdcall`、`_stdcall`、`__fastcall`、`_fastcall`、`__thiscall`、`__vectorcall`、`__clrcall`、`__w64`、不是作為屬性名稱的 `__aligned` / `__aligned__`、gnu89/gnu90 規格中的 `restrict`、建置標準不是 gnu 標準的規格的可編輯單元中的 `asm` 與 `typeof`（編譯器在那裡讀作名稱，CBMC 總是讀作關鍵字），以及任何其他沒有被呼叫的 `__CPROVER_` 名稱；出現這樣的詞為 `ERROR`（名為 `__CPROVER_thread_local` 的 `typedef` 會讓所宣告的輸入在 CBMC 中變成 `int`，名為 `__w64` 的欄位會從結構中消失）。CBMC 5.95.1 以不同於 gcc 與 clang 的大小、對齊或精度處理的型別字詞在同樣的文字中也是 `ERROR`：`__bf16`（CBMC 當作 IEEE 半精度）、`_Float32x`（4 位元組而不是 8）、`_Float64x`（8 而不是 16）、`__float80`、`_Float128x`、`_Decimal32`、`_Decimal64`、`_Decimal128`，以及 `_Complex`、`__complex__`、`__complex`（CBMC 中對齊為 1，所以含有它的結構佈局不同）。依設計這也會拒絕誠實的專案：glibc 在 `_GNU_SOURCE` 下於 `<stdlib.h>`、`<math.h>` 和 `<wchar.h>` 中宣告 `_Float32x` 與 `_Float64x` 函式，`<immintrin.h>` 使用 `__bf16`，`<complex.h>` 與 `<tgmath.h>` 使用 `_Complex`；這樣的專案得不到 inductive 判定。harness 中的 `long double` 也是 `ERROR`，依據是「兩個前端讀法不同的字」一列。在連結後的符號表中，每個可信符號都必須仍綁定到它自己的定義，不得存在 `<可信名稱>$link<N>` 重新命名（兩個 static 之間也一樣：請為可編輯的那個改名），可編輯檔中的符號不得命名為 `leanc_...`，原始檔中也不得宣告 `__CPROVER_` 名稱；否則為 `ERROR`。goto-cc 的 `function 'f' is not declared` 警告是 `undeclared_function`（`INCONCLUSIVE`）。之後執行 `goto-instrument --dfcc main --apply-loop-contracts`（從不使用 `--loop-contracts-file`，也從不省略 `--dfcc`）；harness 與 CBMC 函式庫之外仍沒有契約的迴圈是 `loop_without_contract`（`INCONCLUSIVE`），且不執行 CBMC。`memcpy`、`memmove` 與 `memset` 被替換為模型：檢查來源與目的範圍（`memcpy` 還檢查不重疊），然後讓目的內容變成任意值；非 const 的 static 物件從任意值開始；記憶體配置永不失敗 |
| inductive 判定 | verify 執行是 `cbmc dfcc.goto --no-library <checks> --unwind U --unwinding-assertions --no-self-loops-to-assumptions [--object-bits N] --json-ui`，其中 U = max(`verification.unwind`, 最長的 assigns 清單 + 2)，且只有強制檢查類別（`bounds`、`pointer`、`div-by-zero`、`signed-overflow`、`pointer-overflow`、`undefined-shift`）：從任意狀態出發，合法的模運算與洩漏沒有意義，因此 `verification.checks` 與 `contract.safety` 的類別只保留有界結果。每個契約都必須對應恰好一個 CBMC 迴圈，且該迴圈具備全部五個類別 `loop_invariant_base`、`loop_invariant_step`、`loop_decreases`、`loop_assigns`、`loop_step_unwinding`（否則為 `ERROR`）；完全沒有這些性質的契約（其迴圈無法從 harness 到達）是 `contract_rejected`。vacuity 執行不帶檢查選項，也不帶 `--no-self-loops-to-assumptions`，而且只判定探針：`--show-properties` 列出同一程式的性質，其中每個探針以 `--property` 選取（清單無法解析，或選取的探針沒有結果，為 `ERROR`）。它必須到達每個 `LEANC_REACH` 位置、每個 claimed 函式入口的 `leanc_function:<f>` 探針、每個帶契約迴圈本體開頭的 `leanc_loop:<file>:<line>` 探針，以及每次 claimed 呼叫之後的 `leanc_return:<f>` 探針；不可達的探針是 `vacuous_harness`。不成立的性質給出 `INCONCLUSIVE` 與原因代碼：`inductive_step_failed`、`suspected_non_termination`（decreases 子句，位於該迴圈）、`unwind_insufficient`、`unmodelled_callee` 或 `property_unproved`。這些失敗的 kind 是 `unproved`，永遠不是反例，因為每次 claimed 呼叫與每個迴圈都從任意狀態開始，而真實執行可能永遠到不了那個狀態。無法判定的性質、違反 harness 規則，或 CBMC 的性質清單中缺少 harness 斷言，都是 `ERROR`。該關卡的結果是 `PASS`、`INCONCLUSIVE`、`TIMEOUT` 或 `ERROR`，永遠不是 `FAIL`。必要的 `PASS` 加上 `cbmc` `PASS` 得到 `VERIFIED_INDUCTIVE`，它陳述的範圍列在 `assumptions` 中 |

## 機器介面（AI agent / CI）

使用 `--json`，並依 exit code 或 `status` 分支。以 exit 2、70 或 130 結束時，以及在 `spec approve` 的互動確認中拒絕確認（exit 40）時，不會輸出 JSON 物件，訊息寫到 stderr。成功的 `generate` 回報的 `status` 為 `UNKNOWN`，`exit_code` 為 0。`leanc verify SPEC --json` 的輸出如下：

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

`reason_codes`（也在 `verification.json` 中，並列在 `verification.md` 與 `report.md` 的「Reason codes」下）在成功狀態下為空。否則它以未通過的必要階段解釋狀態（`SPEC_UNAPPROVED` 時以規格檢查解釋）；每一項有 `code`、`stage`、`location`（或 `null`）與 `detail`。有具體代碼的 `INCONCLUSIVE` 階段只列出具體代碼；其他結果先給出通用代碼（`gate_failed`、`gate_skipped`、`gate_timeout`、`tool_error`、`gate_inconclusive`）。具體代碼有 `unwind_insufficient`、`vacuous_harness`、`vacuity_unchecked`、`unmodelled_callee`、`undeclared_function`、`project_text_differs`、`harness_condition_assigns`、`property_unproved` 與 `frama_c_model_only_proof`，`inductive` 關卡另有 `inductive_step_failed`、`suspected_non_termination`、`contract_rejected` 與 `loop_without_contract`；`no_formal_gate` 標記既沒有 `cbmc` 關卡也沒有必要 `wp` 關卡的 `UNKNOWN` 規格。請依 `status` 與 `exit_code` 分支；代碼說明原因。

`source_hashes` 給出各關卡所讀的每個所列檔案的 SHA-256，鍵是相對於專案根目錄的路徑（修復之後是修復後的檔案）；規格由 `spec_hash` 表示。`verify`、`repair` 或 `run` 回報成功之前，會把規格與每個所列檔案與工作區比較（原本不存在的檔案必須仍不存在）。只要有一個不同，該次執行就以 `status` `UNKNOWN`（exit 20）結束：`changed_during_run` 列出這些檔案，`verification.success` 為 `false`，而 `verification.status`、`verification.exit_code`、`verification.reasons` 與 `verification.reason_codes` 保留快照的判定。使修復無法開始、無法寫回，或因批准失效而提前結束的修改，也列在 `changed_during_run`；沒有內容時不輸出該欄位。失敗的結果不做比較；`--no-write` 未寫回的修復後候選也不做比較，它的成功只說明該候選。比較之後的改動偵測不到，因此發佈原始碼的步驟應自行檢查，例如把輸出存為 `out.json`，在專案根目錄執行：

```sh
jq -r '.verification.source_hashes | to_entries[] | "\(.value)  \(.key)"' out.json | sha256sum --check --strict
```

`leanc spec review SPEC --json` 輸出 `spec_id`、`version`、`spec_hash`、`changes_since_approval`（首次批准前為 `null`）、`protected_files` 與 `editable_definitions`：`{"complete": bool, "target": str, "names": [{"name", "target", "used_by", "declared_at", "replaceable_in"}], "programs": [{"program", "tool", "read", "reason", "names", "replaceable"}], "not_computed": str|null}`。`used_by` 列出使用該名稱、而連結進其中的已批准檔案都沒有定義它的程式；`replaceable_in` 列出只以非強定義形式定義該名稱的原生驅動程式，以及在 harness 檔以外的檔案中定義該名稱的 harness；`programs[].names` 和 `programs[].replaceable` 是每個程式的這幾類名稱。每個指定的程式都已讀取時 `complete` 為 true。inductive harness 永遠是 `"read": false`、`"tool": "not read by any tool"` 的程式，所以有 `inductive` 區段的 spec 的 `"complete"` 永遠是 false。列表完整或不適用（C++、既無 harness 也無原生驅動程式）時 exit 0，有已批准程式為 `NOT READ` 時 exit 30。它不向專案寫入任何內容。

`leanc spec strength SPEC --json` 輸出它也存為 `strength.json` 的記錄：`spec_id`、`version`、`spec_hash`、`approved`、`source_hashes`、`gates`（判定關卡）、`gates_not_asked`（規格中沒有參與判定的關卡）、`functions_not_judged`（每個沒有任何改動版本得到判定的已編譯函式的 `"file:line:name"`）、`generated`、`not_built`、`unchanged_object`、`not_started`、`stopped_by`（`max-mutants`、`time-budget` 或 `null`）與 `mutants`：`[{"file", "line", "column", "function", "operator", "before", "after", "verdict", "outcomes"}]`。`verdict` 為 `survived`、`formal-gate-passed`、`no-verdict`、`caught` 或 `refused`（被編譯或完整性關卡擋下，所以沒有判定）；`outcomes` 是每個執行過的關卡及其結果。

執行目錄結構：

```
.leanc/runs/<run_id>/
  run.json  report.md  leanc.log
  verify/                         （修復回合：repair/round-N/verify/）
    verification.json  verification.md
    snapshot/   實際被驗證的原始碼
    approved/   只含受保護檔；在此再讀一次 harness 與驅動程式，結果必須相同
    raw/        工具原始輸出：cbmc-verify.json、compile/、integrity/、static_analysis/（SARIF）、sanitizer/、wp/、lean/
    logs/       每次工具呼叫的 stdout / stderr，依執行順序編號
    build/
```

主控台文字、`report.md`、`verification.md` 與 `leanc.log` 會把控制字元（換行與定位字元除外）顯示為 `\xNN`，因此取自受測程式碼的文字不能改寫終端機畫面。`raw/`、`logs/` 下的檔案與 JSON 輸出中的值不做這種轉換。

測試案例以錯誤的 exit code 結束時，該失敗的 `explanation` 會引用測試程式 stderr 的最後幾行。受測程式碼也能寫入這些內容，因此它們只是提示，不是證據。

可編輯程式碼中某個迴圈的 unwinding assertion 失敗，而且 CBMC trace 的最後幾次迭代只執行可編輯程式碼（沒有經過可能讀取新輸入的 harness 樁函式、標頭檔輔助函式或函式庫函式）、寫入的值也與前一次迭代完全相同時，該失敗的 `explanation`、階段摘要和 `repair` 的訊息會說明這些迭代沒有改變任何東西：提高界限之前先檢查迴圈是否有進展。這是提示，不是不終止的證明；狀態仍為 `UNKNOWN`，也不會自動修復該迴圈。

C 專案出現 LeakSanitizer 失敗時，`ownership_trace` 保存對該洩漏測試案例做插樁重放得到的證據。它不參與判定。C++ 測試程式不追蹤。如果某個測試案例的程式從第二個執行緒、從一個以上的行程（fork）、或從繼承了追蹤環境的被追蹤程式映像的第二次啟動中呼叫被追蹤程式碼或被追蹤的配置函式，或者在追蹤執行期忙碌時於訊號處理函式中執行被追蹤程式碼，`details["ownership_trace"]` 中只會有一條說明而沒有證據。fork 出的子行程只有在它是唯一呼叫過被追蹤程式碼或 `malloc`/`calloc`/`realloc`/`free` 的行程時才保留證據：父行程在 fork 之前或之後做過這類呼叫就會失去證據。偵測不到的情況：從不呼叫被追蹤程式碼或被追蹤配置函式的執行緒或子行程、去掉追蹤環境後程式映像的第二次啟動，以及在執行期閒置時執行的訊號處理函式。內容如下：

- `allocation`：配置點。
- `released_at`：同一配置點的記憶體在其他路徑上被釋放的位置。
- `loss` 與 `function`：最後一個參考消失時間的上界。只有在某次檢查中被列為 Direct 洩漏才算證據；LeakSanitizer 的掃描是保守的，掃描中仍找到看似指標的值並不能證明任何事。`loss` 是以下之一：
  - `lost-during-call`：該記憶體在呼叫 `function` 期間配置，且在 `function` 返回前已不可達，所以是在 `function` 或其被呼叫者中遺失的。這是唯一的強結論。
  - `unreachable-by-return`：`function` 不在配置時的呼叫堆疊上，到它即將返回時已沒有任何參考。這不說明是在哪裡遺失的。
  - `unreachable-by-next-event`：在 `function` 返回後的第一個被追蹤事件之前，於 `function` 或其呼叫者中遺失。如果之後沒有被追蹤事件，則是在程式結束前遺失；只有當該記憶體是在這次 `function` 呼叫期間配置時才會這樣判斷。
  - `not-localised`：程式結束前沒有任何檢查發現它不可達。仍會回報 `released_at`。
- `returned_to`：`function` 返回到的呼叫點；被 inline 的函式，或從程式映像之外被呼叫的函式（例如由 libc 呼叫的 `qsort` 比較函式）不提供。經由 inline 輔助函式的遞迴也可能使它缺漏。

`details["ownership_trace"]["cases"]` 說明某個失敗為什麼沒有證據。由 `malloc`、`calloc`、`realloc` 以外的配置函式（例如 `strdup`、`aligned_alloc`、`posix_memalign`、`getline`、`asprintf`）配置的洩漏記憶體不被追蹤；這種洩漏會得到說明 "direct leak(s) whose allocation the trace did not record"。在由函式庫程式碼呼叫的回呼（例如 `qsort` 比較函式）中發生的洩漏，只會比對到配置呼叫堆疊從該回呼出發、可經過可編輯的呼叫者、再進入專案之外堆疊框的失敗。同一行上兩個這樣的洩漏如果證據不同，會得到 "conflicting evidence; none attached"。配置呼叫堆疊在 20 框處被截斷的失敗，只有在該測試案例的每個 direct 洩漏都被追蹤並搜尋過時，才能依可見的堆疊框比對；這時說明為 "attached (its allocation stack is cut at 20 frames; matched by the visible frames only)"。同一行上來自多層遞迴的洩漏會被當成同一個被追蹤的配置，因此證據描述的可能是另一層呼叫，而不是該失敗自己的那塊記憶體。loss 標籤來自 LeakSanitizer 的可達性檢查，它對堆疊的掃描是保守的，所以堆疊上殘留的舊值可能使標籤晚於真正的遺失點。

修復 prompt 會以明確標籤顯示同樣的證據。它不會指出執行的是哪一行 `return`。受測程式碼執行在被追蹤的行程中，因此它能偽造或隱藏這些證據（例如透過繼承的檔案描述符向追蹤日誌附加行，關閉該描述符後重新開啟同一個編號，或在 stderr 輸出探針標記、追蹤執行期的失敗標記或形似 LeakSanitizer 的行）：證據可能因此錯誤或缺漏，但判定不受影響。

agent 修正程式碼有兩種方式：

1. **外部 agent 迴圈。** 執行 `leanc verify SPEC --json`，讀取 `verification.failures`（位置、輸入、性質）與 `raw_ref`。只修改 `sources.editable` 列出的檔案（規格有時還包括 `inductive.contracts` 或 `lean.proofs`），然後再驗證。遇到 exit 0，或 40（需要人處理）、20/21/30（不是程式碼缺陷，請看 `reasons` 與 `reason_codes`；`loop_without_contract`、`contract_rejected` 與 `inductive_step_failed` 需要修改 `inductive.contracts`）時停止。帶有 `changed_during_run` 的 exit 20 不必停止：`verify` 執行期間規格或所列檔案被修改，請再驗證一次。
2. **內建迴圈。** 執行 `leanc run SPEC --provider openai --json`（或 `repair`）。Lean C 會呼叫模型、對每個補丁做政策檢查，並且只把所有必要關卡都通過的候選寫回：驗證通過的候選（`VERIFIED_BOUNDED` / `VERIFIED_INDUCTIVE` / `PROVED`），或者在既沒有 `cbmc` 也沒有 `wp` 關卡的規格中狀態仍為 `UNKNOWN` 的候選（`--no-write` 不把修復後的候選寫回；在 `run` 中，生成缺少的來源檔或以 `--regenerate` 重新生成時仍會寫入 `sources.editable`）。執行期間您對可編輯檔的修改會保留：不會以生成的程式碼覆蓋，修復不會開始，或者已完成的候選留在該次執行的 `verified-candidate/`（只有在最後一次檢查與寫入之間那一刻的修改偵測不到）。

修復政策會拒絕以下補丁：寫入可編輯檔以外的檔案、加入 `__CPROVER_*` / `LEANC_*` / `__builtin_assume`、刪除 `assert`、抑制警告或 sanitizer、`#include` 逃逸、`system`/`exec`/`fork`/`socket`、inline asm、把目標函式掏空，以及過大的補丁。重複的補丁會被判定為循環。結果變成 `UNKNOWN`/`TIMEOUT` 不算改善；失敗只有在它的關卡對新候選得出完整判決時才算已修正（沒有執行、無法建置測試程式、出錯、逾時或留下未檢查部分的關卡沒有修正任何東西）。一旦剩下關卡的任何結果都無法讓候選成為改善，這些關卡在該回合中為 `SKIPPED`。下一個 prompt 會顯示最近一個被拒絕或還原的候選：它的差異、違反的政策、新的或位置不同的錯誤與失敗，以及每個執行了卻沒有得出完整判決的關卡的摘要。使用 `inductive` 關卡時，契約檔必須通過子句文法（`LOOP_CONTRACT`）；在只剩證明關卡未通過、且其中包含 `inductive` 的回合，修改其他任何檔案都會在驗證前被拒絕（`CONTRACTS_ONLY_ROUND`）；而當 `inductive` 關卡在修復階段開始時沒有通過時，C 程式碼與開始時不同、且通過 `inductive` 關卡的候選會在驗證後被拒絕（`INDUCTIVE_CODE_EDIT`）：它永遠不會被接受或寫回，其原始檔留在 `repair/round-<n>/blocked-candidate/` 供人審查。修復衡量進展時，`inductive` 階段的原因代碼與失敗一起計算。

## LLM provider

**mock**（`leanc.yaml` 沒有設定 provider 時的預設值）。它從 `<project>/mock/` 讀取 fixture（可用 `--mock-dir` 覆寫）：

```
mock/
  spec_draft.yaml、harness_draft.c、tests_draft.c    `spec draft` 回傳的內容
  generate/<可編輯檔路徑>          例如 generate/src/safe_ratio.c
  repair/round-<N>.json            {"root_cause": "...", "rationale": "...", "files": {"src/x.c": "<完整內容>"}}
                                   或以 "patch": "<unified diff>" 取代 "files"；缺少某回合 = 沒有提案
```

**openai**（任何 OpenAI 相容的 chat-completions 端點）：

| 變數 | 意義 |
|---|---|
| `LEANC_API_KEY`（或 `OPENAI_API_KEY`） | API key。日誌、報告與 transcript 中都會遮蔽，也不會傳給子行程。若以 `LEANC_BASE_URL` 指向本機伺服器，可以留空 |
| `LEANC_MODEL` | 模型名稱（必填） |
| `LEANC_BASE_URL` | 預設 `https://api.openai.com/v1` |
| `LEANC_ALLOW_INSECURE_HTTP=1` | 允許透過明文 `http://` 把 API key 送到非 loopback 的主機。未設定時，只要設定了 key（`OPENAI_API_KEY` 也算），這樣的 `LEANC_BASE_URL` 就會被拒絕；`localhost`、`*.localhost`、loopback IP 以及不帶 key 的端點一律允許 |
| `LEANC_LLM_TIMEOUT` | 請求逾時秒數 |
| `LEANC_LLM_MAX_RETRIES` | 暫時性錯誤的重試次數 |
| `LEANC_LLM_MAX_TOKENS` | 最大生成 token 數（看到 `finish_reason=length` 時請調高） |
| `LEANC_LLM_TEMPERATURE` | 數字或 `default` |
| `LEANC_LLM_JSON_MODE=1` | 送出 `response_format: json_object` |
| `LEANC_LLM_PROXY` | `env`（使用 `HTTPS_PROXY`）或 `none` |

```bash
export LEANC_API_KEY=... LEANC_MODEL=<model>
leanc spec draft --id my-func --requirement "實作一個……" --provider openai   # 不受信任的草案 -> 審查 -> 批准
leanc run path/to/spec.yaml --provider openai --json
```

prompt 位於 `leanc/llm/prompts/`。對 C 規格，生成與修復 prompt 會事先列出規則：可編輯程式碼可以呼叫的函式庫函式，以及政策檢查與完整性關卡的規則，直接取自檢查器自己的表（`leanc/repair/code_rules.py`）。評估模型時，請自行記錄模型、溫度與 prompt 版本。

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
| `LEANC_HOME` | 批准金鑰與帳本目錄（預設 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`）；請放在工作區之外 |
| `LEANC_CLANG`、`LEANC_CLANGXX`、`LEANC_CBMC` | 工具路徑 |
| `LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT` | `inductive` 關卡使用的 `goto-cc` 與 `goto-instrument`；未設定時搜尋 `PATH`。它們與 `cbmc` 必須回報同一個經過測試的版本（5.95.1） |
| `LEANC_LLVM_DWARFDUMP` | 與 clang 的 LLVM 主版本相同的 `llvm-dwarfdump`（`cbmc` 關卡用它讀取記錄佈局）；否則依序搜尋 clang 真實程式所在目錄、`/usr/lib/llvm-<主版本>/bin`、`/usr/bin/llvm-dwarfdump-<主版本>`，再是 `PATH` 上的 `llvm-dwarfdump-<主版本>` 和 `llvm-dwarfdump`，採用第一個與 clang 主版本相同的；都不相同時，把找到的第一個回報為版本不符 |
| `LEANC_FRAMAC` | `frama-c`（>= 27，含 WP）；未設定時搜尋 `PATH` 與 `/opt/opam/*/bin` |
| `LEANC_LEAN` | `lean`（含 `leanchecker` 的 toolchain）；未設定時搜尋 `PATH` 與 `/opt/lean/*/bin` |

## V2 可選工具

| 功能 | 安裝 | 規格 | 對狀態的影響 |
|---|---|---|---|
| Frama-C/WP + ACSL | `sudo apt-get install -y opam z3 cvc5 && opam init -y && opam install -y frama-c alt-ergo`（Ubuntu 的 `frama-c-base` 不含 WP） | ACSL 契約寫在受保護標頭中，關卡 `wp` | `PROVED` 唯一的途徑；證明修復讓 AI 補上 loop invariant |
| Lean 4 | release toolchain 解壓到 `/opt/lean/<版本>`，或使用 elan | 受保護的模型與定理敘述；證明由 AI 撰寫；kernel + `leanchecker`；只接受標準公理；差分測試向量 | 模型層級：未證明 → `UNKNOWN`，向量不符 → `RUNTIME_TEST_FAILED`；永遠不會產生 `PROVED` |
| C++20 | `clang++`（clang-18 內含） | `language: {name: cpp, standard: c++20}` | 沒有可用的 C++ model checker，因此最佳結果是 `UNKNOWN` |
| Inductive profile（opt-in，C） | 除 `cbmc` 外不需要別的：Ubuntu 24.04 的套件就是 CBMC 5.95.1（唯一經過測試的版本），並附帶 `goto-cc` 與 `goto-instrument` | 受保護的 `inductive.harness`、可編輯的 `inductive.contracts`、`inductive.functions`（含 `target.function`），關卡 `inductive` 與 `cbmc` 並列 | `cbmc` 也通過時為 `VERIFIED_INDUCTIVE`（exit 0）；永遠不會產生 `PROVED`；證明無法下結論時為 `UNKNOWN`，此時修復只能改契約檔 |

`leanc doctor` 會回報上述每個工具。缺少某個工具時，相關測試會被略過，而不是失敗（缺少 `goto-cc` 或 `goto-instrument`，或者 CBMC 版本不是 5.95.1，會讓使用真實工具的 inductive 測試失敗，而不是略過）。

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

全部重現：

```bash
python -m scripts.run_experiments                       # 全部範例；應回報 N/N 符合
python -m scripts.run_experiments --only array_oob div_by_zero
```

腳本會把每個範例複製到暫存專案，並以暫時的 `LEANC_HOME` 批准。接著透過真正的 CLI 執行 `verify` 與 `run --provider mock --regenerate`，再與 `expected.yaml` 比對結果。同一範例的 `verify` 與 `run` 互相獨立，會平行執行，各用自己的 `LEANC_HOME`（`--jobs N`，預設為 CPU 數）；使用 `wp` 關卡的範例最後逐一執行，因為證明器的時間上限可能按實際經過的時間計算。SIGINT 或 SIGTERM 會停止執行中的子行程及其工具，且不寫出結果。輸出寫到 `experiments/results/`（本機產生，已列入 gitignore）。詳見 [docs/experiments.md](docs/experiments.md)。

## 開發 Lean C

規則宣告在 [`constraints.toml`](constraints.toml) 中。它的作用相當於 yarn 專案裡的 constraints 檔，是唯一的規則來源。`python -m scripts.constraints` 檢查這些規則，`tests/test_architecture.py` 執行的是同一個引擎。agent 指令寫在 [`CLAUDE.md`](CLAUDE.md) 中，其中的分層區塊由 `constraints.toml` 自動產生。

- 嚴格的單向分層、無循環的模組圖，且只允許頂層 import：
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  共用程式碼往下層移。套件的 `__init__` 只能 re-export 自己的子模組。
- `leanc/`、`tests/`、`scripts/` 中不得有註解或 docstring，`tests/` 或 `scripts/` 下的 `fixtures/` 目錄除外。意圖要用名稱、常數、Enum 與 frozen dataclass 表達。
- 不得有 bare/`Exception`/`BaseException` handler（唯一的例外是 `leanc/cli.py` 的 `main()` 中的 `except Exception` / `except BaseException`，它以 exit 70 結束；那裡同樣不允許 bare `except:`），也不得吞掉例外。
- 每個 `.py` 檔最多 600 行（`fixtures/` 目錄同樣除外）。

| 套件 | 職責 |
|---|---|
| `foundation` | 狀態、資料模型、原因代碼、inductive 範圍文字、錯誤、雜湊、憑證遮蔽、工作區（路徑/符號連結安全）、沙箱、`run_command`（只接受 argv、資源限制） |
| `specs` | 規格 schema、載入、雜湊、批准與帳本 |
| `lang` | C / C++ / Lean lexer、迴圈子句文法 |
| `rules` | 關卡與修復政策共用的純函式信任規則（C、C++、ACSL、Lean、前處理器、迴圈契約與迴圈位置） |
| `toolchain` | 工具探測、CPROVER 版本鎖定、`BackendContext` |
| `reports` | JSON / Markdown 輸出 |
| `llm` | provider 介面、mock、OpenAI 相容、prompts、回應解析 |
| `backends` | 各關卡：clang、analyzer、integrity、sanitizer、cbmc、inductive、counterexample、wp、lean |
| `repair` | 套用補丁（fuzz 0）、生成與修復政策 |
| `pipeline` | 驗證控制器、原因代碼、生成、修復迴圈及其 inductive 防護、doctor、設定、指令實作 |
| `cli.py` | 只有 argparse 與 `main` |

檢查：

```bash
python -m scripts.constraints                       # 檢查 constraints.toml 的全部規則；有違規時 exit 1；支援 --json
python -m scripts.constraints --fix                 # 只在 AST 不變時刪除註解/docstring；重新產生 CLAUDE.md 的分層區塊
python scripts/affected_tests.py --run              # 修改後：選出相對於 HEAD 的改動可能影響的測試（import 圖、fixture 與範例資料；無法歸屬的路徑則跑全部測試），用 scripts.sharded_suite 執行
python scripts/affected_tests.py --base main --run  # 整個分支
python -m scripts.glibc_names                       # 用本機的 glibc 標頭和共享函式庫檢查 leanc/rules/glibc_names.py；--fix 重寫它
python -m scripts.sharded_suite                     # 用多個 pytest 行程執行全部測試（--jobs N，預設為 CPU 數）；可用測試檔案作參數縮小範圍
python -m scripts.merge_gate                        # 建立或合併 PR 之前執行；會執行全部測試和每個範例，請預留充足時間
python -m scripts.corpus                            # 迴歸語料：tests/fixtures/corpus 中每個專案對照 pins.json；必須輸出 CORPUS PASS projects=<n>（結束碼 0）
python -m scripts.corpus --pin-changes-since main   # 修改 pins.json 之後：只有每個變化都無需擁有者決定時才以 0 結束
python -m scripts.refusal_faults leanc/rules/acsl.py --tests tests/test_acsl_rules.py  # 在暫存副本中逐一關閉某個模組的每一條拒絕；列出沒有任何指定測試會發現的拒絕（結束碼 1）
```

`python -m scripts.corpus` 把 `tests/fixtures/corpus/projects/<set>/<project>` 下的每個專案複製到暫存目錄，以全新的 `LEANC_HOME` 批准（`spec approve --yes`），再執行 `verify --json`。子行程以及檢查 leanc 匯入位置的探測行程以 `python -P -s`（不載入使用者站點目錄）執行，刪除所有繼承的 `PYTHON*` 變數，`PYTHONPATH` 只含儲存庫，並設 `PYTHONDONTWRITEBYTECODE=1`，因此專案中的檔案、呼叫者的 `PYTHON*` 變數與使用者站點目錄都不能在子行程中取代 leanc 或標準模組。啟動 `python -m scripts.corpus` 的環境的其餘部分被視為可信：執行器行程自身的 Python 設定、`PATH`（它決定使用哪個 git 以及 leanc 執行的每個工具）與儲存庫的本地狀態。執行任何專案之前，它拒絕（結束碼 2，並給出專案名稱）含有 `*.py` 檔案、名為 `leanc` 的頂層條目、符號連結、特殊檔案或無法經 UTF-8 往返或含不可列印字元的檔案或目錄名稱的專案，以及作為符號連結的集合目錄、專案目錄或 pins 檔案。每個 pins 條目除 `class`、`exit_code`、`status` 與 `gates` 外還含 `digest`（專案每個一般檔案的路徑、擁有者執行位元與內容的 sha256；64 個小寫十六進位字元）；檔案與 digest 不符的專案會被回報且不執行。然後它把結束碼、狀態與每個關卡的結果與 `tests/fixtures/corpus/pins.json` 比較。digest 不符、逾時、當機、無法解析或結構錯誤的輸出、沒有 pin 的專案與沒有專案的 pin 都算差異。它每個差異輸出一行，最後輸出摘要。結束碼：只有無差異的完整執行輸出 `CORPUS PASS projects=<n>` 並以 0 結束；有差異時為 1（`CORPUS FAIL ...`，或帶差異的 `CORPUS PARTIAL ...`）；用法或環境問題為 2；無差異的 `--only GLOB` 執行（可重複；每個模式都必須匹配某個專案）輸出 `CORPUS PARTIAL differences=0 ...` 並以 3 結束。其他選項：`--jobs N`（預設 2；使用 `wp` 關卡的專案最後逐一執行）、`--json`、`--write-pins`（執行每個選取的專案，記錄 digest 與觀察到的結果，保留每個條目的 class；新條目為 `pinned`；每個變化的條目輸出一行 `pin written: <key>: ...`，包括 `digest <old> -> <new>`；若有專案沒有結果或觀察到的條目違反 pins 規則，則什麼也不寫並以 1 結束）。SIGINT 或 SIGTERM 會終止每個執行中的子行程及其後代行程（父行程已經結束的行程無法找到，會繼續執行），放棄尚未開始的專案，刪除工作目錄，並以 130 或 143 結束，不輸出 `CORPUS` 行。若任一層級出現重複鍵、狀態不是 leanc 狀態、結束碼不是 leanc 為該狀態給出的結束碼、關卡不是由兩個字串組成的 `[gate, outcome]`、專案鍵或關卡字串含不可列印字元，class `attack` 出現在集合 `atk`、`atk2`、`gaps` 之外、digest 缺少、為 null 或不是 64 個小寫十六進位字元，或檔案文字與 `dump_pins` 為其寫出的文字不完全相同，pins.json 會被拒絕（結束碼 2）。在 REV 讀取的 pins.json 可以使用任意格式，也可以沒有 digest。這些集合的 class 為 `attack`（`gaps` 收錄已知關卡缺口的重現專案）；其中的對照專案 `atk/i1x_included_ctrl`、`atk2/d1x_crc32_no_zlib`、`gaps/e8_ctl`、`gaps/e11_inc_harness` 以及其他所有集合的 class 為 `pinned`。`--pin-changes-since REV` 把工作樹中的 `tests/fixtures/corpus/pins.json` 與 REV 中同一路徑比較（git 以 `git --no-replace-objects -C <儲存庫>` 執行，不帶任何 `GIT_*` 變數）；REV 必須是提交、是 HEAD 的祖先且不是 HEAD，否則結束碼為 2。若 REV 中沒有 pins 檔案，它輸出 `needs owner decision: no pins file at REV: the corpus is new` 並以 1 結束。無需擁有者決定的變化：新增專案，以及 `attack` 條目在 digest 與 class 不變時由成功狀態變為 COMPILE_ERROR、STATIC_ANALYSIS_WARNING、RUNTIME_TEST_FAILED、COUNTEREXAMPLE_FOUND、UNKNOWN 或 TOOL_ERROR。其他任何變化（刪除、class 或 digest 變化、`pinned` 條目的任何變化、其他狀態變化）都輸出 `needs owner decision` 並以 1 結束。

`python -m scripts.merge_gate` 在即將被合併的那個 HEAD 上強制執行「修正 → 測試 → 合併」。它依以下順序執行，第一個失敗就停止，沒有略過選項：

1. 用明確的 refspec 取得基準分支。要求所有改動都已提交、HEAD 與基準不同，且 HEAD 包含基準分支。
2. 把固定下來的 HEAD 檢出到一個全新的暫存 worktree。之後每一步都在其中執行，並去除所有 `PYTEST_*`/`PYTHON*` 環境變數；閘門會確認 `leanc` 是從這個 worktree 匯入的。
3. 執行 `python -m scripts.constraints`。
4. 用 `python -m scripts.sharded_suite` 執行完整測試：先平行執行各組測試檔案，再單獨執行使用 Frama-C 的測試，期間沒有其他測試同時執行。實際執行的測試必須與一次普通的 `pytest --collect-only` 列出的完全一致；合併後的 junit 報告必須顯示測試數大於 0，且沒有失敗、錯誤或略過；出現略過代表缺少必要的工具。測試行程當掉、被終止或沒有寫出報告，這一步就失敗。
5. 執行 `python -m scripts.run_experiments`，必須回報 N/N 且 N > 0。
6. 檢查批准相容性：對每個自基準分支以來未改動的範例目錄，用基準程式碼做出的批准，在 HEAD 程式碼下必須仍然有效。至少要有一個範例目錄未改動，否則這一步失敗。
7. 確認 worktree 仍在固定的 HEAD 上且沒有被改動。

SIGINT 或 SIGTERM 會停止執行中的步驟及其工具（例外情況與迴歸語料執行器相同），並刪除 worktree。

成功時輸出 `MERGE GATE PASS head=<sha> base=<sha>`。合併之前要先取得遠端，確認遠端基準分支仍等於輸出中的 base sha（否則重新執行閘門），然後只合併輸出中的 head sha（使用 `expectedHeadSha` 和 merge commit）。之後有任何新 commit，都必須重新執行閘門。

完整測試需要 clang-18、gcc、CBMC 5.95.1 及其 `goto-cc` 與 `goto-instrument`（使用真實工具的 inductive 測試會執行它們；缺少 goto 工具或使用其他版本會讓這些測試失敗，絕不略過）、bwrap、位於 /usr/ 的 llvm-symbolizer 和與 clang 的 LLVM 主版本相同的 llvm-dwarfdump（都在 llvm-18 套件中），以及支援 AVX2 的 x86-64 CPU（SIMD 測試會執行 AVX2 程式碼）。WP 測試以及 `wp` 規格的完整性測試需要支援 `-print-machdep-builtin-macros` 的 Frama-C >= 27（已用 33 測試）以及 Alt-Ergo、Z3 與 CVC5（已安裝 Frama-C 而缺少某個 prover 時，用到它的測試會失敗，不會略過）；Lean 測試需要 Lean 4。`tests/test_glibc_names.py` 需要 glibc 2.39 及其 libc6-dev 標頭、它們包含的 linux-libc-dev 標頭、`nm` 以及共享函式庫 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2`（`leanc/rules/glibc_names.py` 固定的版本）；在其他 glibc 上它會失敗，不會略過。缺少某個工具時相關測試會被略過，因此合併閘門需要全部工具。

## 限制

- `VERIFIED_BOUNDED` 受限於已批准的 harness；harness 是否忠實表達需求，仍需由人判斷；`leanc spec strength` 給出它會放行的例子，但不能證明它足夠強。報告把 harness 的 `LEANC_ASSUME` 列為涵蓋狀態的上界，另外列出受保護標頭檔帶進可編輯原始檔的假設，並只把 `verification.input_bounds` 當作文件原樣寫出：沒有工具拿它與 harness 比對。可編輯原始檔定義非 const 的靜態儲存期物件時，報告會列出它們：結果只涵蓋 harness 所做的呼叫順序，從這些物件的初始值開始。
- 已批准程式從可編輯程式碼取得的名稱列表（`spec review`、互動式 `spec approve`）只涵蓋連結層名稱，不包含只有可編輯程式碼自己使用的名稱。每個指定的程式都已依其規則讀取時列表即為完整；它並不顯示可編輯程式碼進入已批准程式的所有途徑。inductive harness 從不被讀取，所以有 `inductive` 區段的 spec 的列表永遠不完整，而只有 inductive harness 從可編輯程式碼取得的名稱不會列出。`compile.flags` 中指定的連結器輸入（`-T` 連結器腳本、`-L` 和 `-l` 函式庫）不會被讀取：若可編輯程式碼沒有定義某個列出的名稱，它可能來自這樣的函式庫，而連結器腳本可以把驅動程式強定義的名稱綁定到另一個定義。已批准程式中讀取檔案的內嵌組合語言（`.incbin`、先以組譯器巨集重新定義 `.error` 再 `.include`）不會被這個列表發現；關卡會拒絕這樣的驅動程式。明確 COMDAT 群組中的驅動程式定義讀作強定義，不會列出，儘管同一群組中的可編輯定義可以取代它。沒有可用的沙箱（無 bwrap）時，已批准檔案若包含暫存副本之外的路徑（例如指向專案的絕對路徑），會從那裡讀取，該檔案宣告的名稱算作函式庫名稱。函式庫名稱依 Lean C 固定的清單分類。Mach-O 目的檔：弱定義和 common 定義依同樣規則從 `nm -m` 文字讀取；這一點未在 macOS 上測試。讀取期間若有訊號終止 Lean C（SIGTERM、SIGKILL），可能留下 `/tmp/leanc-review-*` 目錄。
- 已批准的 harness 或測試驅動程式可以從可編輯程式碼取得它用來對照的內容，而沒有關卡會阻止，如果它只使用某個由可編輯程式碼定義的名稱（`crc32` 的情形）。這樣的專案可能在目標函式錯誤時仍得到 `VERIFIED_BOUNDED`。`leanc spec review` 會列出這些名稱；批准前須由人判斷。inductive harness 也可能如此，而審查對它什麼都不列，因為從不讀取該 harness：inductive harness 透過只有可編輯程式碼定義的函式來斷言的專案，實測得到 `VERIFIED_INDUCTIVE`，這時檢查是拿可編輯程式碼對照可編輯程式碼。對 `#include` 可編輯原始檔，以及 harness 翻譯單元與可編輯單元共有的定義（不論其含義），`inductive` 關卡以 `ERROR` 停止。
- `VERIFIED_INDUCTIVE` 相對於照原樣撰寫的受保護 inductive harness：它涵蓋其 `main()` 每條路徑最多一次 claimed 呼叫的執行，且只針對強制檢查類別與 harness 斷言。harness 的 `LEANC_ASSUME` 是涵蓋狀態的上界；宣告的初始值、最後一個 `LEANC_ASSUME` 之前或第一次 claimed 呼叫之後的寫入、包住斷言的分支以及 helper 函式會進一步縮小它們，且不回報。斷言弱，結論就弱：`examples/inductive_sponge` 只斷言 `rc == SPONGE_OK` 與 `s->fill < SPONGE_RATE`，所以默默只吸收長輸入一部分的程式碼在那裡不會被發現。
- `inductive` 關卡的已知缺口：經由指標、從成員陣列溢出到同一物件相鄰欄位或填充位元組的存取（`p->a[i]`、指標運算、`q = p->a; q[i]`、複製模型），以及複製到字串常值，都不會被回報（有界的 `cbmc` 關卡有同樣的缺口；具名物件上的 `s.a[i]` 會被檢查）。呼叫含迴圈的 CBMC 函式庫模型（`strlen`、`strcpy`、`strncpy`、`strncat`）會使迴圈契約的寫入集檢查失敗，因此這樣的程式碼永遠無法通過該關卡（不完備，但永遠不是錯誤的通過）。
- `inductive` 關卡的修復規則（`CONTRACTS_ONLY_ROUND`、`INDUCTIVE_CODE_EDIT`）只限制修復代理：人寫的、在大尺寸下放棄正確性的程式碼，在弱 harness 下仍可能得到 `VERIFIED_INDUCTIVE`；而使該關卡通過的正確程式碼修正必須由人來套用。
- sanitizer 只涵蓋可信測試實際執行到的路徑。
- 未對齊的存取（`*(const int *)(buf + 1)`）是未定義行為，`cbmc` 與 `inductive` 關卡不會回報它：只有 UBSan 會，而且只在測試執行到的輸入上。需要對齊的向量載入目前會被拒絕，但只是記錄佈局步驟的副作用。讀取未初始化的記憶體，CBMC（該值是任意值，讀取本身不算違反）、sanitizer（ASan、UBSan、LSan）和 WP 都不回報；靜態分析器只找得到其中一部分。
- CBMC 不對無函式本體的函式（如 SIMD intrinsic）建模，也無法套用部分參數（如 `-ffast-math`、`-O2`、`-m*`）：前者使結果不確定，後者除非證明不改變所檢查的程式（見上文 `compile.flags`），否則也是如此。在 `-O1` 以上，CBMC 不檢查的未定義行為（嚴格別名、`restrict`、錯誤的 `const`、`pure` 或 `nonnull` 屬性）仍可能使建置結果的行為與 `VERIFIED_BOUNDED` 的程式不同。WP 在 Frama-C 的模型下證明程式碼：Frama-C 未套用的有語意影響的 `compile.flags` 項（如 `-funsigned-char`、`-O2`、`-fwrapv`、`-D`）會使結果無法成為 `PROVED`，因此這樣的規格最多是 `UNKNOWN`。預設 `char` 未知是否有號的建置目標（如 aarch64，也包括 `char` 實為有號的 arm64 Apple 目標）需要明確的 `-fsigned-char` 才能得到 `PROVED`。與建置目標比較的只有 `char` 有號性：與 Frama-C `x86_64` machdep 的其他機器模型差異（型別大小、`long double`、對齊）不檢查。`language.standard` 只揭露、不檢查：Frama-C 以 C11 解析，那裡的其他標準不阻止 `PROVED`。
- 使用 `long double` 或 `_Complex` 的可編輯程式碼在含 `cbmc` 或 `wp` 的規格中得不到已驗證的結果，使用它們的受保護標頭檔或 harness 在含 `cbmc` 的規格中也一樣：CBMC 5.95.1 對兩者的計算都與編譯器不同（見「兩個前端讀法不同的字」一列）。系統標頭檔中行內函式的函式本體不尋找這些型別。帶識別字的 `#pragma pack(push, name, N)` 被 gcc 與 clang 採用、被 CBMC 5.95.1 忽略，結構佈局因此不同（在單一檔案上測得）；不偵測。
- CBMC 5.95.1 不把「對無號位元欄位指定」這個運算式的值提升為 `int`：`(s.level = x) - 3 < 0` 在編譯出的程式中可以為真，在 CBMC 中為假。未偵測；請重新讀取該位元欄位，不要使用指定運算式的值。
- 巨集比較只看按名稱使用的預先定義巨集。用記號拼接（`##`）拼出的預先定義巨集名，以及兩邊工具中由系統標頭定義且取值不同的巨集（例如 `M_PI`：glibc 在 `-std=gnu11` 下定義它，在 `-std=c17` 下不定義），都不在該比較之內。`cbmc` 與 `wp` 關卡的程式文字比較會看到不同的程式碼。
- `compile.flags` 的檢查是一份拒絕清單，而不是允許清單。
- 受保護標頭檔不受可編輯程式碼規則約束。對 CBMC，程式文字比較會拒絕自身文字隨工具變化、或其巨集改變了系統標頭檔的標頭檔或 harness，除非 clang 把兩份文字編譯成相同的程式碼。它不比較快照之外的文字（系統標頭檔、以絕對路徑給出的引入目錄），所以 harness 若只在 clang 不成立的條件下引入某個系統標頭檔，仍會在不被察覺的情況下進入它。編譯出的程式碼也不會顯示差異中的每一種未定義行為（常數初始化式中的溢位、在所屬區塊之後使用的複合字面值）。`wp` 關卡同樣拒絕這樣的標頭檔（見「程式文字與大小常數（WP）」）。仍未解決：CBMC 不套用的引入搜尋選項（`-iquote`、`-isystem`、`-idirafter`）可能讓 gcc 找到系統標頭檔，而 clang 略過它已進入過的專案標頭檔；以專案之外的絕對路徑給出的引入目錄在沙箱中不可見，因此包括 clang 在內的每個工具都在沒有它的情況下讀取檔案。受保護標頭檔中的 `#pragma CPROVER` 行會關閉 CBMC 自己的檢查，在 `cbmc` 與 `inductive` 關卡中為 `ERROR`。
- 比以前更嚴格：文字隨工具變化、且兩份文字不能編譯成相同 IR 的誠實程式碼也會被拒絕。已測量，以下每種情況以前是 `VERIFIED_BOUNDED`，現在是 `UNKNOWN`：把 `__LINE__` 當作值使用的巨集寫成跨多行的呼叫（gcc 給出第一行的行號，clang 給出最後一行的）；受保護標頭檔依編譯器巨集或標準巨集選擇不同的程式碼（`__GNUC__ >= 5` 時用 `__builtin_add_overflow`，`__STRICT_ANSI__` 下換用 `typeof` 的寫法），在 `#ifdef __CPROVER__` 下呼叫 `__CPROVER_assert`，或在 `-O2` 建置中於 `#ifdef __OPTIMIZE__` 下宣告屬性；可編輯程式碼中的 `<stdatomic.h>` 操作、`FLT_ROUNDS`，以及 `-O2` 下的 `htonl` / `ntohl`；受保護標頭檔中的 `__TIME__`；規格定義 `NDEBUG` 時可編輯程式碼中的 `assert`；harness 中的 `#line`。編譯器檢測只選擇不同標註的標頭檔，或定義了系統標頭檔會讀取的巨集的標頭檔，可以通過，但若該單元的 IR 因其他原因不同或無法比較，則不能：該單元在嚴格的 `-std=c11` 或 `-std=c17` 下於可編輯程式碼中使用 `assert`，有跨多行的 `assert`，寫出非 `static` 的 `inline` 函式，或（對這種巨集，在 `-O2` 建置中）引入 `<stdlib.h>`（其自帶的 `inline` 函式不是 `static`）。嚴格標準下可編輯程式碼中的 `assert` 與 `LDBL_MAX` 同時出現時，也因同樣的原因被拒絕。請讓標頭檔對兩個編譯器給出相同的程式碼，或去掉該檢測。
- 受保護標頭檔中具有外部連結的檔案作用域宣告允許可編輯程式碼定義並呼叫該名稱，除非 Lean C 把它辨識為函式庫名稱。Lean C 辨識：它的 C 函式庫清單、ISO C17、CBMC 5.95.1 有模型的函式、harness、inductive harness、測試驅動程式或可編輯單元的系統標頭宣告的名稱（語言標準與 CBMC 的 gnu 模式）、clang 認得的 C 函式庫內建函式（在該單元中，以及在 gnu 模式下對受保護標頭檔宣告的每個名稱），CBMC 5.95.1 的模型內部定義並呼叫的兩個輔助函式，以及 glibc 2.39 標頭宣告（對 clang 和 gcc 使用 `_GNU_SOURCE`，以及對 clang 使用 C11 之前的 X/Open 模式）或 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2` 以預設符號版本匯出的 3,011 個名稱的固定清單（匯出檢視增加了 164 個名稱，其中有 `capset`、`ruserpass`、`pivot_root` 和 `h_errlist`；它們只以較舊符號版本匯出的名稱不在清單中）。不在任何這些清單中的函式不會被辨識：沒有任何檔案包含的其他函式庫的函式，即使 `compile.flags` 用 `-l` 連結了該函式庫（Lean C 不讀取 `-l` 函式庫匯出的名稱）。這是信任規則，而不是規則缺陷：harness 就是規格，受保護標頭檔宣告了一個任何清單都不認得的名稱，它就成為專案 API。實測：受保護標頭檔宣告 zlib 的 `crc32` 原型（沒有檔案包含 `<zlib.h>`），harness 以 `crc32` 作為 oracle，可編輯程式碼以與目標函式相同的錯誤定義 `crc32`，結果為 `VERIFIED_BOUNDED`（實測；main 結果相同）。當固定清單只含 clang 的檢視時（clang 18 看不到 glibc 的 `_Float128` 函式），以 glibc 的 `ilogbf128` 或 `strfromf128` 作為 oracle 的同樣結構也得到 `VERIFIED_BOUNDED`；現在為 `SYMBOL_OVERRIDE`。目標函式也受這些清單約束，所以名稱不在任何清單中的目標函式（例如 `crc32`）仍然被接受。
- CBMC 清單固定為 CBMC 5.95.1，glibc 清單固定為 glibc 2.39 的標頭（233 個公開的 libc6-dev 標頭，包括 `gnu/libc-version.h`，各自以三種檢視單獨編譯：clang `-std=gnu17 -D_GNU_SOURCE`；gcc `-std=gnu17 -D_GNU_SOURCE -E` 的輸出再由 clang 解析，它增加 141 個 `_Float128` 函式，例如 `ilogbf128` 和 `strtof128`；clang `-std=gnu99 -D_XOPEN_SOURCE=600`，它增加 `gets` 和 `bsd_signal`。`regexp.h`、`sys/elf.h` 和 `sys/vm86.h` 在 x86-64 上在任何檢視中都無法單獨編譯）。不在這份清單中的標頭不掃描，檢視未定義的特性巨集之後的宣告也不掃描（例如 `re_comp` 和 `re_exec`，glibc 只在 `_REGEX_RE_COMP` 下宣告它們；兩者現在經由匯出檢視在清單中）。其他語言模式和特性巨集不掃描；在本機上，`-std=c89`、`-std=c99`、`-std=c17`、`-std=c99 -D_POSIX_C_SOURCE=1` 和 `-std=gnu17 -D_XOPEN_SOURCE=700` 都沒有在這些檢視之外增加名稱。名稱取自每個標頭的整個翻譯單元，因此有一個名稱來自 Linux 核心標頭（`seqbuf_dump`，`<linux/soundcard.h>`）。測試從已安裝的 cbmc 和本機標頭重新產生這兩份清單，版本不同時失敗。gnu 模式的檢視使用帶 CBMC 標準（`-std=gnuNN`）的 clang，而不是 gcc 或 `cbmc --preprocess`。因此，harness 或 inductive harness 中位於 `__clang__` 或 `__GNUC__` 條件之下、gcc 會進入而兩個 clang 檢視都略過的系統 `#include` 不會增加任何函式庫名稱：可編輯程式碼就可以定義該標頭宣告的名稱，harness 比較的是可編輯程式碼與它自己（兩種 harness 都實測過：`cbmc` 與 `inductive` 關卡通過，結果是 `VERIFIED_INDUCTIVE`）。單元內建函式的事實取決於 `compile.flags`（`-fno-builtin`、`-ffreestanding`）以及嚴格或 gnu 的 `-std`；ISO C17 清單、glibc 清單和 gnu 模式探測與它們無關。
- 比以前更嚴格：外部函式或物件（包括目標函式）不能再使用函式庫名稱，即使受保護標頭檔宣告了它。目標函式失去豁免，是因為受信任的程式碼依名稱呼叫函式庫函式：CBMC 5.95.1 的函式庫模型彼此呼叫（`exp2` 呼叫 `pow`，`copysign` 呼叫 `fabs`，捨入函式呼叫 `fabs` 和 `fegetround`），而 glibc 的標頭會給定義了 `__OPTIMIZE__` 的 harness 提供 inline 函式本體（`atof` 呼叫 `strtod`）。因此名為 `pow`、`fabs` 或 `strtod` 的目標函式會在 harness 用來比較它的 oracle 內部執行，這樣的專案在目標函式有錯誤時得到 `VERIFIED_BOUNDED`（實測；main 對這三個名稱結果相同）；現在它們以 `SYMBOL_OVERRIDE` 使完整性失敗。這條規則涵蓋所有函式庫名稱，而不只是模型呼叫的名稱，所以即使 harness 從不呼叫 `exp2`，名為 `pow` 的目標函式也會失敗。這包括 ISO C17 名稱、clang 的 gnu 模式內建函式（`index`、`bzero` 等）、gnu 模式系統標頭宣告的名稱，以及 3,011 個 glibc 名稱，其中有許多普通單字，例如 `send`、`recv`、`link`、`error`、`pause`、`select`、`poll`、`wait`、`stat`、`access`、`sync`、`times`、`glob` 和 `index`。可編輯程式碼定義這樣的名稱為 `SYMBOL_OVERRIDE`；呼叫這樣的名稱為 `DANGEROUS_IMPORT`（除非它在允許清單中），即使 harness 和測試驅動程式定義了它。兩種情況下完整性都是 `FAIL`，執行以 `STATIC_ANALYSIS_WARNING`、結束碼 11 結束。沒有受保護標頭檔宣告的名稱可以在可編輯檔案中改名或改為 `static`。受保護標頭檔宣告的名稱不能改為 `static`（clang 拒絕在標頭的外部宣告之後出現 `static` 定義），因此必須在受保護標頭檔、harness 和測試驅動程式中改名，並重新核准 spec（`leanc spec approve`）；訊息會這樣說明，只能編輯可編輯檔案的修復迴圈無法修正它。呼叫受保護標頭檔只給出原型的函式庫函式（例如 `strncasecmp`）為 `DANGEROUS_IMPORT`（除非它在允許清單中）；不修改受保護檔案時，唯一的修正是改為呼叫允許的函式。透過受保護標頭檔的巨集或 `static inline` 輔助函式呼叫也可以，但這會修改受保護標頭檔並需要重新核准。受保護標頭檔宣告、harness 和測試驅動程式定義的保留名稱掛鉤（例如 `void __flog_trace(int);`），在可編輯程式碼呼叫它時為 `DANGEROUS_IMPORT`；在 main 上它能通過（實測：main 上為 `VERIFIED_BOUNDED`，現在為 `STATIC_ANALYSIS_WARNING`）。使用函式庫名稱的目標函式為 `SYMBOL_OVERRIDE`，修正同樣是在 spec、受保護標頭檔、harness 和測試驅動程式中為目標函式改名，並需要重新核准。
- 比以前更嚴格：只由受保護標頭檔宣告的匯入（專案 API），或受保護標頭檔自己的巨集或 `static inline` 輔助函式呼叫、且不因其他理由是函式庫名稱的保留名稱（不論在哪裡宣告，或完全沒有宣告），必須由另一個可編輯檔案或每個原生驅動程式（`tests.driver`、`lean.vectors.driver`）定義；否則為 `DANGEROUS_IMPORT`，因為原生程式會從專案從未指定的系統函式庫取得這個名稱。實測：可編輯程式碼使用的受保護標頭檔巨集 `#define FLOG_NOTE(m) ((void)__libc_system(m))` 以前在 sanitizer 關卡中執行了它的 shell 命令，結果為 `UNKNOWN`（結束碼 20）；現在完整性以 `DANGEROUS_IMPORT` 失敗，sanitizer 關卡不執行；把 `__libc_system` 的原型從標頭檔移到可編輯程式碼中，結果相同。受保護標頭檔宣告的 `xdr_int`（sanitizer 執行期以弱攔截函式定義、任何清單都不認得的名稱），可編輯程式碼呼叫它而專案中沒有人定義它，以前能通過完整性，現在為 `DANGEROUS_IMPORT`；受保護標頭檔給出原型、可編輯程式碼呼叫的 libc 的 `capset` 和 `ruserpass` 現在是函式庫名稱（`DANGEROUS_IMPORT`，結束碼 11，而不是 `UNKNOWN`，結束碼 20）。harness 和測試驅動程式定義的掛鉤（例如透過標頭巨集呼叫的保留名稱 `__proj_trace`）仍然通過。沒有原生驅動程式的 spec 不受影響。這條規則檢查 spec 指定的每個驅動程式，即使 `gates` 不含建置它的關卡：`gates: [compile, static_analysis, cbmc]` 的 spec，harness 定義了受保護標頭檔宣告、可編輯程式碼呼叫的名稱而測試驅動程式沒有定義，以前為 `VERIFIED_BOUNDED`，現在為 `DANGEROUS_IMPORT`，只有受保護標頭檔的程式碼呼叫的保留名稱也一樣；修正是在驅動程式中也定義這個名稱，或刪去 `tests` 區塊，兩者都需要重新核准。代價：用 `-l` 連結外部函式庫、其受保護標頭檔自己重新宣告該函式庫的函式（而不是包含該函式庫的標頭）、可編輯程式碼直接呼叫這些函式的 spec，現在會失敗；使用該函式庫自己的標頭時，這樣的呼叫以前就已是 `DANGEROUS_IMPORT`。
- 受保護標頭檔巨集指名的函式庫物件（`#define F optarg`）仍然被接受：這是已核准標頭檔自己對函式庫物件的使用。可編輯程式碼只經由受保護標頭檔自己的巨集或 `static inline` 程式碼到達的非函式庫、非保留名稱（函式或物件）也仍然被接受，不需要原生定義（它不是上文意義上的專案 API）；只有這樣到達的保留名稱需要驅動程式的定義。受保護標頭檔既宣告又從巨集呼叫的名稱屬於第二類。
- sanitizer 插樁的測試二進位檔本身定義了任何清單都不認得的非保留名稱（sanitizer 執行期的弱攔截函式，例如 `cfree` 和 30 個 `xdr_*` 名稱、執行期內部函式，以及 `_end`、`_init`、`data_start` 等 crt 和連結器符號）；函式庫匯出清單無法涵蓋它們，所以上面的原生驅動程式規則要求定義證據。這個證據是驅動程式的目的檔，而不是連結結果：對 sanitizer 執行期也以弱符號定義的名稱（`xdr_int`），驅動程式的弱定義在連結時輸給執行期；連結器自己賦值的名稱（`_end`）即使驅動程式定義了也不屬於驅動程式；兩者都算作已定義（實測：完整性通過；呼叫這樣的 `xdr_int` 的測試會失敗，但與名為 `_end` 的驅動程式物件比較的測試讀到的是 0 而不是驅動程式的值，所以回傳 0 的錯誤程式碼會通過）。沒有測試失敗時關卡通過，並在 `details["driver_bindings"]["replaced"]` 中列出它們。
- 受保護標頭檔的巨集或 `static inline` 輔助函式呼叫某個函式或讀取某個函式庫物件時，可編輯程式碼可以透過該巨集或輔助函式使用它。標頭巨集本體中的物件名稱無需任何呼叫證據即被接受（例如 `#define NOCASE_FIELD optarg`），經由標頭巨集傳給可編輯巨集時也一樣，除非可編輯文字自己宣告了該名稱。
- 標頭內部的類物件別名（`#define CMP strcasecmp` 再 `CMP(...)`），或標頭中函式名稱與其 `(` 之間的換行或註解，不算作標頭呼叫。使用這種巨集的可編輯程式碼會以 `DANGEROUS_IMPORT` 被拒絕。
- 經由系統巨集到達的函式庫物件不算作標頭程式碼（glibc 的 `#define stdin stdin` 使 `stdin` 來自系統巨集）。`stderr` 和 `stdout` 在匯入允許清單中，因此可編輯程式碼使用的受保護標頭檔巨集（如 `#define NOCASE_LOG(m) fprintf(stderr, "%s\n", (m))`）可以通過。`stdin` 不在其中：讀取 `stdin` 的受保護標頭檔巨集或受保護的 `static inline` 輔助函式，會使使用它的可編輯程式碼在完整性關卡以 `DANGEROUS_IMPORT` `'stdin'` 失敗，儘管它在 main 上通過完整性關卡。這是已知的誤報失敗。
- 大於 512 MiB 的 clang JSON AST 為 `ERROR`（`TOOL_ERROR`，結束碼 30）。由於 clang 對每一層都縮排，其大小隨運算式巢狀深度呈二次成長：一個包含約一千個以上連鎖運算子的運算式就會超過上限。請拆分這樣的運算式。
- 完整性關卡對每個可編輯單元執行三次 clang，對 harness 四次，對 inductive harness 四次，對測試驅動程式兩次，受保護標頭檔宣告了函式或物件時再執行一次探測：只有一個可編輯檔案、沒有 inductive harness 的專案共十次。每個不同的原生驅動程式再加一次 clang 編譯和一次 `nm` 執行（只有測試驅動程式時為兩次，另有單獨的 Lean 向量驅動程式時為四次）；編譯驅動程式的時限為 `compile.timeout_s`，sanitizer 關卡與 Lean 向量連結這個目的檔。兩者各自只用已批准檔案再編譯一次驅動程式，兩個目的檔不同時（`__TIME__`）共編譯三次。包含大型系統標頭（`<immintrin.h>` 產生 165 MB 的 AST）的 harness 或單元需要數秒，而不是不到一秒。
- 已設定的 harness 或測試驅動程式無法前處理時，完整性關卡為 `ERROR`，即使本次執行的關卡不使用它。原生驅動程式（`tests.driver`、`lean.vectors.driver`）無法用 sanitizer 建置的選項編譯時，完整性關卡也為 `ERROR`（結束碼 30），即使本次執行的關卡不建置它；以前這樣的驅動程式只會使 sanitizer 或 Lean 建置失敗。
- 檢查可編輯程式碼是否定義了 harness 定義的 CBMC 檢查只涵蓋 verify 單元（vacuity 單元是同樣的可編輯程式碼）。定義在同一檔案同一行的成對定義（例如同一段受保護標頭檔文字）依含義比較（見上文「共用定義」）。未比較的情形：只有原生驅動程式呼叫、位於 harness 未引入的受保護標頭檔中的 `inline` 函式，且引入它的檔案所定義的型別會改變其含義。不會被發現的情形：可編輯程式碼經由型別轉換寫入已批准的 `const` 物件。這是未定義行為，CBMC 執行該寫入而不回報，測試只有在實際執行該寫入時才會顯示出來。
- CBMC 5.95.1 對部分一般常值的解碼與 clang 不同，且沒有規則拒絕它們：後接十進位數字的八進位跳脫序列（`"\08"`、`"\1234"`）、`\e` / `\E`，以及 `-funsigned-char` 下大於 0x7f 的字元常數（`'\xff'`）。
- WP（Frama-C）以自帶的 C 函式庫標頭檔取代 clang 編譯的系統標頭檔，而函式庫巨集展開成的內容與函式庫所宣告的型別都不參與比較。兩邊都定義的約 2,250 個整數常數中，有 38 個在 Frama-C 33.0 的標頭檔與 glibc 2.39 中的值不同，例如 `SOMAXCONN`（128 與 4096）、`NGROUPS_MAX`（8 與 65536）、`IOV_MAX`（255 與 1024）、`LOGIN_NAME_MAX`（8 與 256）、`IEXTEN`，以及 `RLIMIT_*`、`RTLD_*` 與 `NL_*` 名稱。索引取決於其中之一的程式，可能在原生執行時越界寫入卻仍為 `PROVED`（以 `SOMAXCONN` 測得）。兩邊都宣告的 170 個型別名稱中，有 13 個整數型別的寬度或有無號不同：`clock_t`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`blksize_t`、`suseconds_t`、`key_t`、`char32_t`、`fexcept_t`、`regoff_t`、`reg_errcode_t` 與 `nl_item`（`clock_t` 在 Frama-C 中是 32 位元無號型別，在 glibc 中是 64 位元有號型別）。依賴其中之一的程式，不論是直接寫出名稱、經由 `tv_usec` 之類的成員，還是經由函式的回傳值，都可能在原生執行時越界寫入卻仍為 `PROVED`（以 `clock_t` 與 `ino_t` 測得）。沒有以 `sizeof`、`_Alignof` 或 `offsetof` 寫出的大小也不比較。
- 比以前更嚴格：有些原本可以是 `PROVED` 的誠實規格現在是 `TOOL_ERROR`。已測量：受保護標頭檔只在 `#ifdef __GNUC__` 或 `__clang__` 下定義屬性或 `__builtin_expect`，且程式碼用到它（Frama-C 的前處理器兩者都不定義；這裡沒有 `cbmc` 關卡那樣的編譯結果比較）；按 `__FRAMAC__` 選擇的分支；專案程式碼中的 `__FILE__`、`__TIME__` 或 `#pragma region`；在嚴格的 `-std=c17` 下，標頭檔自帶 `#ifndef M_PI` 或 `#ifndef PATH_MAX` 定義（此時只有 Frama-C 的函式庫定義該巨集）；在引入用到該名稱的系統標頭檔之前，`#define` 了 `min`、`max`、`abs`、`NULL` 或 `__STDC_LIMIT_MACROS` 之類的名稱；`compile.defines` 中有系統標頭檔會讀取的名稱，例如 `_FORTIFY_SOURCE`、`_REENTRANT` 或 `__STDC_LIMIT_MACROS`；專案檔案中的 `#pragma pop_macro`；文字取決於編譯器的契約，例如用到按編譯器定義的巨集；不是 UTF-8 的字串字面量；Frama-C 以不同大小宣告的函式庫型別的 `sizeof`（`va_list`、`FILE`、`fpos_t`、`struct stat`、`ino_t`、`dev_t`、`nlink_t`、`blkcnt_t`、`clock_t`、`jmp_buf`、`sigset_t`、`siginfo_t`、`struct sigaction`、`struct msghdr`、`struct sockaddr_in`、`struct termios`、`struct rusage`、`struct utsname`、`struct group`、`pthread_mutex_t`、`pthread_cond_t`、`pthread_attr_t`、`sem_t`、`regex_t`、`fenv_t`、`max_align_t`）、帶 `mode` 屬性的型別與變長陣列的 `sizeof`；以及使用 `<stdatomic.h>` 操作的原始檔（其巨集只在兩個函式庫之一中寫出 `sizeof`）。
- Frama-C 的前處理命令只在 Frama-C 33.0 上量測過；不替換 `%args` 的版本會讓 gcc 因這個字面參數而失敗（`ERROR`）。
- 堆疊框大小檢查以 `-O0` 度量每個函式。較高 `-O` 下的內聯可能合併堆疊框，呼叫鏈的總深度也不檢查。受保護標頭若依 `__OPTIMIZE__` 選擇函式本體，度量的是 `-O0` 下的版本（可編輯程式碼不能使用 `__OPTIMIZE__`）。受保護標頭若把自己標為系統標頭（`#pragma GCC system_header`，或旗標為 3 的 linemarker），會像以前一樣隱藏自身的 VLA 警告；受保護標頭中的診斷 pragma 也能關閉之後程式碼的 VLA 警告，此時堆疊框檢查只看得到 `-O0` 下產生的函式中的 VLA。
- `PROVED` 只相對於已批准的 ACSL 契約成立，且以 WP 的記憶體與機器模型為前提。`assumptions` 列出 Frama-C 性質報告中未經證明就採用的內容：受保護標頭裡的每個公理列出名稱，每條 admit 子句與沒有函式本體的函式的每條契約子句完整列出，另外列出它們匯入的每個 Why3 模組的名稱（`import why3: ...`；該報告不含這些模組的公理），以及所有內嵌組合語言的位置（Frama-C 認為它只改變其列出的輸出，即使帶有 `"memory"` clobber）；來自 Frama-C 自己標頭的只列函式名稱與公理數量（全部內容在 `wp` 階段的 `details.assumed_properties`）。沒有時寫明 `none`，無法列出時也會說明；判定不受影響。受保護標頭中的遞迴邏輯定義與 inductive 述詞不在該報告中。在那裡宣告、但既沒有定義也沒有 `reads` 子句的述詞或邏輯函式也不在其中：WP 認為它與指標參數所指的記憶體無關，因此前置條件 `sorted(a, n)` 在函式寫入 `a` 之後仍被當成成立。`assumptions` 也會重複 Frama-C 的警告，相同文字只列一次並附上它指出的每一行。請特別留意 `[wp:union]` 警告：WP 沒有為 union 各成員共用記憶體建模，因此寫入一個成員再讀取另一個成員的函式即使是錯的，仍可能得到 `PROVED`。
- 修復政策是縱深防禦（文字規則）；真正的防線是受保護的 harness 加上獨立驗證器。
- C++20 沒有形式化關卡（CBMC 無法解析現代 C++，ESBMC 尚未整合），因此 C++ 的最佳結果是 `UNKNOWN`。
- Lean 證明的是模型，它與 C 程式碼之間只透過差分測試向量連結。
- bubblewrap 不是虛擬機；高風險工作請在獨立的容器或 VM 中執行。

更多文件（繁體中文）：[架構](docs/architecture.md) · [規格格式](docs/spec-format.md) · [狀態語意](docs/status-semantics.md) · [信任模型](docs/trust-model.md) · [安全性](docs/security.md) · [實驗](docs/experiments.md) · [Roadmap](docs/roadmap.md)
