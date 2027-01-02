# 開發 Lean C

[README](../README.zh-Hant.md) · [English](development.md) · [简体中文](development.zh-Hans.md) · **繁體中文**

本頁寫給修改 Lean C 本身的人。它列出原始碼的規則、各個套件、修改之後與合併之前要執行的檢查，以及完整測試需要的工具。

目錄：

- [原始碼的規則](#原始碼的規則)
- [套件](#套件)
- [檢查](#檢查)
- [範例](#範例)
- [迴歸語料](#迴歸語料)
- [合併閘門](#合併閘門)
- [完整測試需要的工具](#完整測試需要的工具)

## 原始碼的規則

規則宣告在 [`constraints.toml`](../constraints.toml) 中。它的作用相當於 yarn 專案裡的 constraints 檔，是唯一的規則來源。`python -m scripts.constraints` 檢查這些規則，`tests/test_architecture.py` 執行的是同一個引擎。agent 指令寫在 [`CLAUDE.md`](../CLAUDE.md)（處處適用的規則）和 [`.claude/rules/`](../.claude/rules)（各組模組的規則）中；`CLAUDE.md` 的分層區塊由 `constraints.toml` 自動產生。

- 嚴格的單向分層、無循環的模組圖，且只允許頂層 import：
  ```
  foundation < specs, lang, reports < rules, toolchain, llm < backends, repair < pipeline < cli < __main__
  ```
  共用程式碼往下層移。套件的 `__init__` 只能 re-export 自己的子模組。
- `leanc/`、`tests/`、`scripts/` 中不得有註解或 docstring，`tests/` 或 `scripts/` 下的 `fixtures/` 目錄除外。意圖要用名稱、常數、Enum 與 frozen dataclass 表達。
- 不得有 bare/`Exception`/`BaseException` handler（唯一的例外是 `leanc/cli.py` 的 `main()` 中的 `except Exception` / `except BaseException`，它以 exit 70 結束；那裡同樣不允許 bare `except:`），也不得吞掉例外。
- 每個 `.py` 檔最多 600 行（`fixtures/` 目錄同樣除外）。

## 套件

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

## 檢查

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

## 範例

腳本會把每個範例複製到暫存專案，並以暫時的 `LEANC_HOME` 批准。接著透過真正的 CLI 執行 `verify` 與 `run --provider mock --regenerate`，再與 `expected.yaml` 比對結果。同一範例的 `verify` 與 `run` 互相獨立，會平行執行，各用自己的 `LEANC_HOME`（`--jobs N`，預設為 CPU 數）；使用 `wp` 關卡的範例最後逐一執行，因為證明器的時間上限可能按實際經過的時間計算。SIGINT 或 SIGTERM 會停止執行中的子行程及其工具，且不寫出結果。輸出寫到 `experiments/results/`（本機產生，已列入 gitignore）。詳見 [docs/experiments.md](experiments.md)。

## 迴歸語料

`python -m scripts.corpus` 把 `tests/fixtures/corpus/projects/<set>/<project>` 下的每個專案複製到暫存目錄，以全新的 `LEANC_HOME` 批准（`spec approve --yes`），再執行 `verify --json`。子行程以及檢查 leanc 匯入位置的探測行程以 `python -P -s`（不載入使用者站點目錄）執行，刪除所有繼承的 `PYTHON*` 變數，`PYTHONPATH` 只含儲存庫，並設 `PYTHONDONTWRITEBYTECODE=1`，因此專案中的檔案、呼叫者的 `PYTHON*` 變數與使用者站點目錄都不能在子行程中取代 leanc 或標準模組。啟動 `python -m scripts.corpus` 的環境的其餘部分被視為可信：執行器行程自身的 Python 設定、`PATH`（它決定使用哪個 git 以及 leanc 執行的每個工具）與儲存庫的本地狀態。

執行任何專案之前，它拒絕（結束碼 2，並給出專案名稱）含有 `*.py` 檔案、名為 `leanc` 的頂層條目、符號連結、特殊檔案或無法經 UTF-8 往返或含不可列印字元的檔案或目錄名稱的專案，以及作為符號連結的集合目錄、專案目錄或 pins 檔案。每個 pins 條目除 `class`、`exit_code`、`status` 與 `gates` 外還含 `digest`（專案每個一般檔案的路徑、擁有者執行位元與內容的 sha256；64 個小寫十六進位字元）；檔案與 digest 不符的專案會被回報且不執行。然後它把結束碼、狀態與每個關卡的結果與 `tests/fixtures/corpus/pins.json` 比較。

digest 不符、逾時、當機、無法解析或結構錯誤的輸出、沒有 pin 的專案與沒有專案的 pin 都算差異。它每個差異輸出一行，最後輸出摘要。結束碼：只有無差異的完整執行輸出 `CORPUS PASS projects=<n>` 並以 0 結束；有差異時為 1（`CORPUS FAIL ...`，或帶差異的 `CORPUS PARTIAL ...`）；用法或環境問題為 2；無差異的 `--only GLOB` 執行（可重複；每個模式都必須匹配某個專案）輸出 `CORPUS PARTIAL differences=0 ...` 並以 3 結束。其他選項：`--jobs N`（預設 2；使用 `wp` 關卡的專案最後逐一執行）、`--json`、`--write-pins`（執行每個選取的專案，記錄 digest 與觀察到的結果，保留每個條目的 class；新條目為 `pinned`；每個變化的條目輸出一行 `pin written: <key>: ...`，包括 `digest <old> -> <new>`；若有專案沒有結果或觀察到的條目違反 pins 規則，則什麼也不寫並以 1 結束）。

SIGINT 或 SIGTERM 會終止每個執行中的子行程及其後代行程（父行程已經結束的行程無法找到，會繼續執行），放棄尚未開始的專案，刪除工作目錄，並以 130 或 143 結束，不輸出 `CORPUS` 行。若任一層級出現重複鍵、狀態不是 leanc 狀態、結束碼不是 leanc 為該狀態給出的結束碼、關卡不是由兩個字串組成的 `[gate, outcome]`、專案鍵或關卡字串含不可列印字元，class `attack` 出現在集合 `atk`、`atk2`、`gaps` 之外、digest 缺少、為 null 或不是 64 個小寫十六進位字元，或檔案文字與 `dump_pins` 為其寫出的文字不完全相同，pins.json 會被拒絕（結束碼 2）。

在 REV 讀取的 pins.json 可以使用任意格式，也可以沒有 digest。這些集合的 class 為 `attack`（`gaps` 收錄已知關卡缺口的重現專案）；其中的對照專案 `atk/i1x_included_ctrl`、`atk2/d1x_crc32_no_zlib`、`gaps/e8_ctl`、`gaps/e11_inc_harness` 以及其他所有集合的 class 為 `pinned`。`--pin-changes-since REV` 把工作樹中的 `tests/fixtures/corpus/pins.json` 與 REV 中同一路徑比較（git 以 `git --no-replace-objects -C <儲存庫>` 執行，不帶任何 `GIT_*` 變數）；REV 必須是提交、是 HEAD 的祖先且不是 HEAD，否則結束碼為 2。若 REV 中沒有 pins 檔案，它輸出 `needs owner decision: no pins file at REV: the corpus is new` 並以 1 結束。

無需擁有者決定的變化：新增專案，以及 `attack` 條目在 digest 與 class 不變時由成功狀態變為 COMPILE_ERROR、STATIC_ANALYSIS_WARNING、RUNTIME_TEST_FAILED、COUNTEREXAMPLE_FOUND、UNKNOWN 或 TOOL_ERROR。其他任何變化（刪除、class 或 digest 變化、`pinned` 條目的任何變化、其他狀態變化）都輸出 `needs owner decision` 並以 1 結束。

## 合併閘門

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

## 完整測試需要的工具

完整測試需要 clang-18、gcc、CBMC 5.95.1 及其 `goto-cc` 與 `goto-instrument`（使用真實工具的 inductive 測試會執行它們；缺少 goto 工具或使用其他版本會讓這些測試失敗，絕不略過）、bwrap、位於 /usr/ 的 llvm-symbolizer 和與 clang 的 LLVM 主版本相同的 llvm-dwarfdump（都在 llvm-18 套件中），以及支援 AVX2 的 x86-64 CPU（SIMD 測試會執行 AVX2 程式碼）。WP 測試以及 `wp` 規格的完整性測試需要支援 `-print-machdep-builtin-macros` 的 Frama-C >= 33（已用 33.0 測試）及其 `e-acsl-gcc` 與 `ocamlfind`，以及 Alt-Ergo、Z3 與 CVC5（已安裝 Frama-C 而缺少某個 prover 或 `e-acsl-gcc` 時，用到它的測試會失敗，不會略過）；第二個 SAT 求解器的測試需要隨 Lean 提供的 `cadical`；Lean 測試需要帶有 `leanchecker`、`leanexport` 與 `con-ron` 的 Lean 4 toolchain（已用 4.35.0 測試；已安裝 Lean 而缺少其中之一時，用到它的測試會失敗）。

`tests/test_glibc_names.py` 需要 glibc 2.39 及其 libc6-dev 標頭、它們包含的 linux-libc-dev 標頭、`nm` 以及共享函式庫 `libc.so.6`、`libm.so.6` 和 `libresolv.so.2`（`leanc/rules/glibc_names.py` 固定的版本）；在其他 glibc 上它會失敗，不會略過。缺少某個工具時相關測試會被略過，因此合併閘門需要全部工具。
