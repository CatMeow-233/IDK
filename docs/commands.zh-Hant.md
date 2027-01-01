# 指令、狀態與設定

[README](../README.zh-Hant.md) · [English](commands.md) · [简体中文](commands.zh-Hans.md) · **繁體中文**

本頁列出 Lean C 的全部指令、選項、狀態、結束代碼與環境變數。當 [README](../README.zh-Hant.md) 中的簡短表格不夠用時，請查閱本頁。本頁也解釋各個名詞，以及批准規格之前看到的審查畫面。

目錄：

- [`leanc doctor`](#leanc-doctor)
- [可選工具](#可選工具)
- [名詞](#名詞)
- [已批准程式從可編輯程式碼取得的名稱](#已批准程式從可編輯程式碼取得的名稱)
- [指令](#指令)
- [選項](#選項)
- [`leanc spec strength`](#leanc-spec-strength)
- [狀態與結束代碼](#狀態與結束代碼)
- [環境變數](#環境變數)
- [LLM provider](#llm-provider)

## `leanc doctor`

`leanc doctor` 會實際執行每個工具，並為每項失敗的檢查給出修復方式；有必要的檢查失敗時以 exit 30 結束。加上 `--json` 可取得機器可讀輸出（`{"ok": bool, "checks": [{name, ok, required, detail, fix}]}`）。若 bubblewrap 沙箱不可用，sanitizer 測試會被略過，整體狀態最多只能是 `UNKNOWN`（見 [安全性](security.md)）。

Ubuntu 24.04 的 `cbmc` 套件是 CBMC 5.95.1，並同時安裝 `goto-cc` 與 `goto-instrument`；只有 opt-in 的 `inductive` 關卡用到它們。doctor 中的 `goto-cc (inductive gate)`、`goto-instrument (inductive gate)` 與 `cbmc release pin (inductive gate)` 三列不是必要檢查，因此永遠不會造成 exit 30：它們回報這兩個工具是否找得到，以及 `cbmc`、`goto-cc`、`goto-instrument` 是否都輸出經過測試的版本標記 `(cbmc-5.95.1)`。否則 `inductive` 關卡為 `ERROR`。有界的 `cbmc` 關卡與 `wp` 關卡只在 CBMC 5.95.1 與 Frama-C 33.0 上量測過：換用其他版本時它們照常執行，也可以通過，但 `leanc doctor` 與報告的假設會寫明這一點。

## 可選工具

Frama-C/WP、Lean 4、`clang++` 以及 `inductive` 關卡用到的另外兩個 CBMC 工具都是可選的；README 說明[各自的作用](../README.zh-Hant.md#可選工具)。

`leanc doctor` 會回報上述每個工具。Frama-C 那一列只有在 `wp` 關卡真能執行時才顯示正常：版本 33 或更新、有 `why3`，並且 OCaml 編譯器能編譯 Lean C 對 WP 的修正。缺少某個工具時，相關測試會被略過，而不是失敗（缺少 `goto-cc` 或 `goto-instrument`，或者 CBMC 版本不是 5.95.1，會讓使用真實工具的 inductive 測試失敗，而不是略過）。

## 名詞

表中的「V2」指可選工具：C++20、Frama-C/WP 與 Lean 4。

| 名詞 | 意義 |
|---|---|
| 專案根目錄 | 最近一個含 `leanc.yaml` 的上層目錄，否則為規格檔所在目錄；可用 `--project-root` 覆寫。`spec draft` 沒有規格檔，未指定 `--project-root` 時使用目前目錄 |
| 規格（`spec.yaml`） | 可信契約：目標簽名、契約、來源檔、編譯/分析/測試/CBMC 設定、必要 `gates`。格式見 [docs/spec-format.md](spec-format.md) |
| 受保護檔 | 規格、`sources.headers`、`verification.harness`、`tests.driver`、`inductive.harness`，以及 V2 的 ACSL 標頭、Lean spec/vectors。生成與修復永遠不會寫入這些檔案 |
| 可編輯檔 | `sources.editable`，規格有相應區段時另有 `lean.proofs` 與 `inductive.contracts`：修復唯一能寫入的檔案（`generate` 只寫 `sources.editable`）。它們不計入批准的雜湊 |
| 批准 | `leanc spec approve` 把規格的語意雜湊與每個受保護檔的 SHA-256 綁進一筆紀錄，並用 `LEANC_HOME`（預設 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`）中的金鑰簽章。任何變更都會導致 `SPEC_UNAPPROVED`，直到重新批准為止，而且 `version` 必須遞增。回滾帳本會拒絕已被取代的批准 |
| 規格草案 | `leanc spec draft` 寫入 `drafts/<id>/`，並標記為 `provenance: ai-draft`：規格，以及模型給出的介面標頭、harness 與測試。草案的 YAML 無法讀取或被規格 schema 拒絕時，會帶著錯誤與被拒絕的 YAML 再問模型一次。在人工審查並批准之前，草案永遠不受信任 |
| 關卡（gate） | 一個驗證階段：`compile`、`integrity`（強制；在編譯關卡通過後執行）、`static_analysis`、`sanitizer`、`cbmc`、opt-in 的 `inductive`，V2 另有 `wp`、`lean`。必須每個必要關卡都執行且通過，才算成功 |
| 執行（run） | 每次 `generate` / `verify` / `repair` / `run` 都會建立 `.leanc/runs/<run_id>/`。`spec draft` 會建立 `.leanc/runs/draft-<UTC 時間戳>-<hex>/`，用來存放它的 `leanc.log` 以及真實 provider 的 `llm/` transcript；除非指令中止（見 exit 2），其中不會寫入 `run.json`，所以 `report latest` 會略過它。`spec strength` 同樣只建立 `.leanc/runs/strength-<UTC 時間戳>-<hex>/`，內含 `leanc.log` 和 `strength.json` |

## 已批准程式從可編輯程式碼取得的名稱

已批准程式從可編輯程式碼取得的名稱。互動式 `spec approve` 的審查畫面和 `leanc spec review SPEC` 依連結層名稱（不含巨集、型別和檔案內區域名稱）列出函式與物件，依程式分三類列：已批准程式使用、連結進該程式的已批准檔案都沒有定義、且不是函式庫名稱的名稱，在該程式中只有可編輯程式碼（AI 撰寫的部分）能定義它們（另一個已批准程式可能自己定義同一名稱）；原生驅動程式只以非強定義形式定義的名稱（`nm` 類型不是強定義 `T`、`D`、`B`、`R`，不是區域字母，也不是未定義的 `U`、`w`、`v`：弱定義 `W`/`V`、common `C`、unique `u`、間接 `i`、絕對 `A`、未知字母），連結時可編輯程式碼中的定義會取代驅動程式自己的定義或與之衝突（完整性關卡拒絕這樣的可編輯定義）；以及 harness 在 harness 檔以外的檔案（通常是受保護標頭檔）中定義的名稱，可編輯程式碼也能編譯同一定義，CBMC 對兩者只保留一個函式本體（只有當該定義在兩者中含義相同時，cbmc 關卡才會通過）。

目標函式總是第一列。已批准程式從這些名稱得到的，就是或可能是可編輯程式碼定義的內容：如果 harness 檢查 `crc_two(b) == crc32(0, b, 2)`，而 `crc32` 只在受保護標頭檔中宣告，那麼它可能比較的是可編輯程式碼與可編輯程式碼，結果仍可能是 `VERIFIED_BOUNDED`。（測試驅動程式與它自己的 `__attribute__((weak))` `crc32` 比較時不會如此：完整性關卡拒絕可編輯程式碼中的那個定義，見下方「[驅動程式的定義](gate-integrity.zh-Hant.md#驅動程式的定義clinux)」。）這個列表只用於顯示：它從不阻止批准，也不改變批准紀錄、帳本、`spec approve` 的 JSON 或任何驗證結果。列表完整只表示每個指定的程式都已依這些規則讀取，不表示可編輯程式碼沒有其他途徑進入已批准程式（見「[限制](limitations.zh-Hant.md)」）。它在一個暫存副本（`/tmp/leanc-review-*`，結束後刪除）中計算；副本中有受保護檔，並在每個可編輯路徑（`sources.editable`、`lean.proofs` 和 `inductive.contracts`）放一個佔位檔，其第一行是 `#error leanc-spec-review-editable-file <path>`，第二行是 `.error "leanc-spec-review-editable-file <path>"`。

Lean C 從不開啟可編輯檔，沙箱內的工具只看得到副本、系統目錄和工具自身所在的目錄，因此只要專案不在這些目錄之內，可編輯檔的內容、是否存在、類型和大小既不影響列表，也不影響執行時間。以 `#include` 包含可編輯檔的已批准程式（也包括經由 `__has_include` 或包含搜尋順序）會在佔位檔上失敗，顯示為 `NOT READ`（「includes the editable file ...」）；內嵌組合語言中一般的組譯器 `.include` 也同樣失敗，但只是盡力而為：已批准程式中的內嵌組合語言仍可能不被發現地讀取檔案（`.incbin`、組譯器巨集）。

harness 用 `cbmc --show-symbol-table` 讀取（其函式本體和初始化式用到、自身沒有本體也沒有初始化式的名稱，以及位置在 harness 檔之外的外部定義；harness 檔自身中的定義，包括暫定定義如 `int g;`，算作 harness 自己的定義，可編輯程式碼在另一位置定義該名稱時 cbmc 關卡以 `ERROR` 停止），每個原生驅動程式用 `clang -c`（sanitizer 建置的選項）和 `nm` 讀取。不論 `spec.gates` 如何，inductive harness 以外的每個指定程式都會被讀取；`spec.gates` 中沒有關卡使用的程式為 `NOT READ` 時，原因會說明這一點。

inductive harness（`inductive.harness`）從不被讀取：它永遠是一列 `NOT READ`（工具欄為「not read by any tool」），所以有 `inductive` 區段的 C spec 的列表永遠不完整，`spec review` 對它 exit 30（C++ spec 不計算列表，結束碼為 0）；`inductive.harness` 與 `verification.harness` 是同一個檔案時，該檔案只作為有界 harness 讀取一次，inductive 那一列仍是 `NOT READ`，而只有 inductive harness 從可編輯程式碼取得的名稱不會列出；批准者必須閱讀該 harness 的文字。當可編輯程式碼可以定義某個名稱（不是 `main`、`nondet_*` 名稱、保留名稱，也不在 Lean C 的 C 函式庫清單中），且依完整性關卡的同一規則它不是函式庫名稱時，才會列出。

無法讀取的程式（工具缺失、工具失敗、逾時、輸出無法解析、檔案缺失或讀取期間被修改、包含了可編輯檔）顯示為 `NOT READ` 並附原因，絕不顯示為空列表。每個工具步驟最多 30 秒，整個讀取最多 120 秒，與 `verification.timeout_s` 無關；未能及時讀取的程式為 `NOT READ`。工具啟動前，互動式 `spec approve`（以及文字模式的 `spec review`）向 stderr 輸出一行，說明這個上限。`spec approve --yes` 不執行任何工具，只多輸出一行，指向 `leanc spec review`。C++ 規格不計算這個列表。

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

## 選項

共用選項：

| 選項 | 適用指令 | 作用 |
|---|---|---|
| `--json` | `report` 以外全部 | stdout 只輸出單一 JSON 物件，日誌寫到 stderr |
| `-v` | `report` 以外全部 | 詳細日誌寫到 stderr |
| `--project-root DIR` | spec、generate、verify、repair、run、report | 覆寫專案根目錄 |
| `--gates a,b` | spec strength、verify、repair、run | 只執行規格關卡的子集（結果最多 `UNKNOWN`）；對 `spec strength` 是判定改動程式的關卡 |
| `--fail-fast` | spec strength、verify、repair、run | 第一個未通過的關卡之後就停止 |
| `--timeout-scale X` | spec strength、verify、repair、run | 工具逾時乘以 X（0.01 到 100）；固定時限不隨之縮放，例如 WP smoke test 中每個 prover 的 2 秒與 4 秒 CPU 時間、工具版本探測 |
| `--jobs N` | spec strength、verify、repair、run | 一個關卡內最多同時執行幾次工具（1 到 64；預設為 `LEANC_JOBS`，否則為 CPU 數，最多 4）。只有當各次執行的記憶體上限總和不超過可用記憶體時才會並行：預設的 `memory_mb: 4096` 下，兩次 CBMC 執行需要 8 GB。這個數字只改變時間：判定、文字及其順序都相同（有兩個例外，單一工作的任意兩次 verify 也一樣：幾乎用滿時限的執行可能完成也可能逾時；SAT 求解器的某次呼叫所需的時間接近 Lean C 改問第二個求解器之前等待的時間時，兩者都可能給出回答，所以寫明的求解器、反例的值、原生重放的輸入以及重放的發現可能不同）；重疊執行的時長總和會大於關卡所用時間；提前啟動但用不到的執行會被停止，也不列入紀錄。`wp` 關卡的證明與 smoke test 旁邊不執行任何東西 |
| `--no-sandbox` | spec strength、verify、repair、run | 不使用 bwrap；動態測試會 `SKIPPED`，結果最多 `UNKNOWN` |
| `--allow-unsandboxed` | spec strength、verify、repair、run | 危險：在沒有沙箱的情況下執行不可信的測試程式（只有這個旗標能這樣做，`leanc.yaml` 不行） |
| `--check-unapproved` | spec strength、verify、repair、run | 對未批准的規格執行關卡，結果僅供參考；狀態仍是 `SPEC_UNAPPROVED`（`spec strength` 沒有狀態，會寫明規格未批准） |
| `--provider mock\|openai`、`--mock-dir D`、`--llm-timeout S` | spec draft、generate、repair、run | 選擇 LLM |

## `leanc spec strength`

`leanc spec strength` 給出已批准的檢查沒有發現的具體程式。它需要一份已經通過各判定關卡的實作，所以在生成之後使用；修改 harness、測試或契約後，也可以在重新批准之前加上 `--check-unapproved` 使用。每個改動程式與目前程式碼只在一個函式本體內有一處不同：換一個運算子、常數加一、`if` 恆假或恆真、`return 0`、去掉一條敘述或一個 `for` 條件，或者函式從第二次呼叫起立即返回。不能編譯的改動，以及最佳化後（`-O2`）目的檔與原程式相同的改動會被丟棄。其餘的先經過編譯與完整性關卡，再由判定關卡判定：規格中的 `sanitizer` 和 `cbmc`，或 `--gates` 指定的關卡。

`inductive`（會同時加入 `cbmc`）、`wp`、`lean` 只有被指定時才執行，與較便宜的關卡同時指定時，只判定所有較便宜的關卡都通過的程式。改動程式依固定的偽隨機順序取用；最多驗證 `--max-mutants` 個（預設 40），超過 `--time-budget` 秒（預設 600）後不再開始新的，但不會中斷正在執行的那一個。`--fail-fast` 在第一個未通過的關卡之後略過該改動程式的其餘關卡：較快，但下面第二份列表會不完整。輸出寫明規格中沒有參與判定的關卡，以及沒有任何改動版本得到判定的已編譯函式（由巨集或標頭檔寫成、Lean C 認不出它在原始碼中的寫法（例如 `int (f)(void) {`）、它的每個改動都被丟棄或拒絕，或執行在輪到它之前就停止），統計每個判定關卡的結果，並列出：

- 存活者：每個判定關卡都通過這個改動程式；
- 某個形式化關卡（`cbmc`、`inductive`、`wp`）通過、但另一個關卡沒有通過的程式，例如只有測試發現的改動；
- 沒有形式化關卡通過、也沒有關卡否定的程式：逾時、工具錯誤，或契約不再得到證明。

存活者不一定是錯誤的程式：它的行為可能與原程式相同，也可能是已批准的文字沒有規定該行為。沒有存活者也不表示規格是完整的：只嘗試了這些小改動。此指令不改變任何判定、批准或專案檔案，無論結果如何都以 0 結束（目前原始碼沒有通過判定關卡、Lean C 認不出任何可改動的函式，或執行期間批准或可編輯 C 程式碼以外的所列檔案有變化時為 2；規格未批准時為 40）。

## 狀態與結束代碼

| exit | 狀態 | 意義 |
|---|---|---|
| 0 | `PROVED` | 必要的 `wp` 關卡證明了已批准的 ACSL 契約與所有 RTE 守衛（smoke test 無異常），WP 套用了每一項有語意影響的 `compile.flags` 以及建置的 `char` 有號性，且程式碼沒有模型缺口。這是 `PROVED` 唯一的來源 |
| 0 | `VERIFIED_INDUCTIVE` | opt-in：滿足 `VERIFIED_BOUNDED` 的全部條件，並且必要的 `inductive` 關卡通過。CBMC 以 DFCC 迴圈契約證明：受保護的 inductive harness 中照原樣撰寫的 `main()` 的每一次執行（每條路徑最多呼叫一次 claimed 函式，即 `inductive.functions` 中的函式），都滿足在該路徑上執行到的 harness 斷言，且只檢查強制檢查類別；每個帶契約的迴圈都以歸納法證明（進入時與一步之後的 invariant、assigns、decreases）；非 const 的 static 物件從任意值開始，記憶體配置總是成功。harness 的 `LEANC_ASSUME` 只是涵蓋狀態的上界（harness 的其他程式碼也會縮小它們，且不回報）；沒有被 claim 的函式與額外的 `verification.checks` 類別只有有界結果；已知缺口見[限制](limitations.zh-Hant.md)。**永遠不會升級為 `PROVED`** |
| 0 | `VERIFIED_BOUNDED` | 對已批准的 harness 允許的輸入，在 unwind 界限內沒有違反；所有迴圈都已完全展開；harness 不是 vacuous。**永遠不會升級為 `PROVED`** |
| 10 | `COMPILE_ERROR` | 編譯錯誤（或在 `warnings_policy: block` 下出現警告） |
| 11 | `STATIC_ANALYSIS_WARNING` | 在 `policy: block` 下有分析器發現，或違反完整性關卡 |
| 12 | `RUNTIME_TEST_FAILED` | sanitizer 回報、exit code 或輸出錯誤，或 Lean 測試向量不符，包括只在專案自己的建置中出現的 |
| 13 | `COUNTEREXAMPLE_FOUND` | CBMC 找到具體反例（真實的執行路徑，即使 unwind 不足也成立），或 Frama-C/WP 的證明器判定某個證明目標不成立（該失敗帶有目標的位置，但沒有輸入或路徑）。`inductive` 關卡永遠不會回報反例 |
| 20 | `UNKNOWN` | 無法下結論：unwind 不足、harness vacuous、某個輸入在編譯後的程式中失敗而 CBMC 沒有找到違反、關卡被略過、只跑關卡子集、沒有形式化關卡（C++）、目標未證明、WP 證明所依據的 `compile.flags` 或建置目標的 `char` 有號性未被 Frama-C 套用、WP 的模型不涵蓋的程式碼（見[模型缺口](gate-wp.zh-Hant.md#模型缺口wp)）、`inductive` 關卡為 `INCONCLUSIVE`（迴圈沒有契約、迴圈契約被拒絕或未證明、性質未證明、探針不可達、函式未宣告）；另外，執行期間規格或所列檔案被修改而撤回的成功 |
| 21 | `TIMEOUT` | 必要工具逾時 |
| 30 | `TOOL_ERROR` | 工具崩潰或輸出無法解析，或 `inductive` 關卡為 `ERROR`（CBMC 工具不是經過測試的版本、違反 harness 規則或可信符號規則）；另外，已建立的 provider 在生成過程中出錯或生成的程式碼被拒絕時（`generate`、`run`），`run` 無法為生成建立 provider 時，以及需要修復但無法建立 provider 時（`repair`、`run`；驗證的判定保留在 `initial_status` / `verification.status`，原因在 `messages`），也是這個狀態 |
| 40 | `SPEC_UNAPPROVED` | 目前的規格與受保護檔沒有有效批准 |
| 50 | `REPAIR_EXHAUSTED` | 修復迴圈結束但沒有成功；修復迴圈不改動工作區 |
| 2 | — | 使用方式或輸入錯誤。若指令此前已建立執行目錄，該次執行會以狀態 `TOOL_ERROR` 記錄，`report` 對它回傳 30（`spec strength` 從不寫入執行記錄） |
| 70 | — | 內部錯誤（traceback 寫到 stderr） |
| 130 | — | 被中斷（Ctrl-C） |

「沒找到反例」不等於成功。逾時、工具錯誤、無法解析的結果、被略過的關卡，都不算成功。必要的 `inductive` 關卡未通過時，結果最好也只是 `UNKNOWN`；所有必要關卡都通過時，必要的 `wp` 關卡給出 `PROVED` 而不是 `VERIFIED_INDUCTIVE`。彙總規則見 [docs/status-semantics.md](status-semantics.md)。

## 環境變數

| 變數 | 意義 |
|---|---|
| `LEANC_HOME` | 批准金鑰與帳本目錄（預設 `$XDG_CONFIG_HOME/leanc`，未設定 `XDG_CONFIG_HOME` 時為 `~/.config/leanc`）；請放在工作區之外 |
| `LEANC_JOBS` | `--jobs` 的預設值 |
| `LEANC_CLANG`、`LEANC_CLANGXX`、`LEANC_CBMC` | 工具路徑 |
| `LEANC_GOTO_CC`、`LEANC_GOTO_INSTRUMENT` | `inductive` 關卡使用的 `goto-cc` 與 `goto-instrument`；未設定時搜尋 `PATH`。它們與 `cbmc` 必須回報同一個經過測試的版本（5.95.1） |
| `LEANC_LLVM_DWARFDUMP` | 與 clang 的 LLVM 主版本相同的 `llvm-dwarfdump`（`cbmc` 關卡用它讀取記錄佈局）；否則依序搜尋 clang 真實程式所在目錄、`/usr/lib/llvm-<主版本>/bin`、`/usr/bin/llvm-dwarfdump-<主版本>`，再是 `PATH` 上的 `llvm-dwarfdump-<主版本>` 和 `llvm-dwarfdump`，採用第一個與 clang 主版本相同的；都不相同時，把找到的第一個回報為版本不符 |
| `LEANC_CADICAL` | 第二個 SAT 求解器，`cadical` 2.1.2（隨 Lean 4.35.0 提供）或 1.7.3（Ubuntu 24.04 的 `cadical` 套件）；未設定時使用 `lean` 旁邊的那一個，然後搜尋 `PATH`。不使用其他版本，也不使用含有字母、數字和 `_./+@,-` 以外字元的路徑；設為其他值（例如 `none`）即關閉 |
| `LEANC_FRAMAC` | `frama-c`（>= 33，含 WP）；未設定時搜尋 `PATH` 與 `/opt/opam/*/bin` |
| `LEANC_LEAN` | `lean`（含 `leanchecker` 的 toolchain）；未設定時搜尋 `PATH` 與 `/opt/lean/*/bin` |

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
