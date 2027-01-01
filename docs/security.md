# 安全性

Lean C 分析並執行 AI 生成的程式碼，因此把它當成潛在惡意輸入。

| # | 要求 | 實作 |
|---|---|---|
| 1 | 不使用 `shell=True` | `leanc.foundation.runner.run_command` 只接受 argv 串列（傳字串會 `TypeError`）；`Popen(shell=False)`；NUL 位元組拒絕 |
| 2 | 結構化參數 | 所有工具呼叫都是 argv 陣列；報告中記錄完整 argv |
| 3 | 限制工作目錄 | 工具在 `run_dir/snapshot` 執行，輸出只寫 `build/`、`raw/`、`logs/` |
| 4 | 路徑穿越 | `Workspace.normalize` 拒絕絕對路徑、`..`、反斜線穿越、NUL；規格中的所有路徑在載入時正規化 |
| 5 | 符號連結 | `Workspace.resolve` 拒絕任何路徑元件為 symlink；`O_NOFOLLOW` 讀取；寫入以同目錄暫存檔 + `os.replace`；規格與批准紀錄不得為 symlink |
| 6 | CPU/記憶體/時間/輸出 | `RLIMIT_CPU`、`RLIMIT_AS`（CBMC）、`RLIMIT_FSIZE`、`RLIMIT_NOFILE`、`RLIMIT_CORE=0`；牆鐘逾時後 `killpg(SIGKILL)` 整個 process group；stdout/stderr 增量讀取並設上限，超過即終止並標記 truncated；ASan 改用 `hard_rss_limit_mb`（ASan 需要巨大虛擬位址空間，不能用 `RLIMIT_AS`）；stdin 以非阻塞方式寫入，避免子行程不讀輸入時繞過逾時 |
| 7 | 測試禁止網路 | bubblewrap `--unshare-all`（net/pid/ipc/uts/cgroup/user namespace），沙箱中只有 `lo` |
| 8 | 不修改工作區外檔案 | 寫入專案檔（生成/修復的原始碼、批准紀錄、草案、init）一律經 `Workspace`；執行產物只寫在 `.leanc/runs/<run_id>/`（建立前檢查符號連結）；leanc 本身在專案根目錄之外只寫 `$LEANC_HOME` 的批准金鑰、帳本與鎖檔，以及 `leanc doctor` 的系統暫存目錄；沙箱未啟用時，工具以 `TMPDIR=/tmp`、`HOME=/tmp` 在主機上執行，其暫存檔寫在主機的 `/tmp`；修復只寫 `sources.editable`、`lean.proofs` 與 `inductive.contracts`；工具（編譯器、CBMC）在沙箱中只能寫 `build/`、`raw/`；**不可信的測試程式**只看得到自己的執行檔目錄（唯讀）與每個案例專屬的空白可寫目錄，看不到快照、`raw/` 或其他關卡的輸出 |
| 9 | 保護規格與 harness | 雜湊鎖定 + HMAC 簽章；修復政策 `PATH_NOT_EDITABLE`；詳見 [trust-model.md](trust-model.md) |
| 10 | 不洩漏憑證 | 子行程使用最小環境（不繼承 `OPENAI_API_KEY` 等）；日誌、報告、LLM transcript、run.json 經 `redact()`（已知環境變數值、`sk-…`、`Authorization: Bearer …`、`api_key=…`、GitHub token） |
| 11 | 補丁政策 | `leanc.repair.policy.check_candidate`：路徑、CPROVER/assume 注入、assert 刪除、警告/sanitizer 抑制、`#include` 逃逸、危險呼叫、inline asm、目標函式被「掏空」、補丁大小；`inductive` 關卡的迴圈契約檔文法（`LOOP_CONTRACT`）、只剩證明關卡且含 `inductive` 的回合只能改契約檔（`CONTRACTS_ONLY_ROUND`）、驗證後的 `INDUCTIVE_CODE_EDIT`（`pipeline/inductive_code_guard.py`） |
| 12 | 隔離執行 | bubblewrap：丟棄所有 capabilities、uid/gid 65534、唯讀系統目錄（`/usr`、`/etc/alternatives`、`/etc/ld.so.cache`、`/etc/ld.so.conf`、`/etc/localtime`）、私有 `/tmp`（bwrap 支援 `--size` 時容量上限 256 MB，否則無上限；報告與 `leanc doctor` 的 sandbox 說明會註明 capped at 256 MB）、新的 `/proc` 與最小 `/dev`、清空環境、`--die-with-parent`；除此之外只看得到該次執行明確綁定的路徑：工具自己的安裝目錄（例如 `/opt/opam/<switch>`、`/opt/lean/<version>`，唯讀）；編譯器、分析器、CBMC（含 `inductive` 關卡的 goto-cc 與 goto-instrument）、Frama-C 另有快照與 leanc 自帶的 include / runtime 目錄（唯讀）、`build/` 與 `raw/`（可寫）；Lean 的各步驟另有該步驟需要的快照與輸出目錄；測試程式見第 8 列；家目錄、`/root`、`/home`、`/opt` 的其他內容不可見；測試寫入的每個檔案上限 64 MB |
| 13 | 程式完整性 | 強制 `integrity` 關卡：物件檔外部符號白名單（介面標頭）、匯入白名單（libc 子集；其中 `memchr`、`strnlen`、`strstr`、`fputc`、`putc` 沒有 CBMC 模型，用到時 `cbmc` 無法通過）、禁止 constructor/destructor/cleanup 屬性與 section、禁止 `_Generic`、`__builtin_types_compatible_p`、`__builtin_classify_type` 與 `mode` 屬性（CBMC 與 clang 的型別判斷不同）、禁止兩個前端讀法不同的字（`_Nonnull`、`__pascal`、`_Float16`、`_Float64x`、`__auto_type`、`__PRETTY_FUNCTION__`、`ext_vector_type`、範圍 `[0 ... 7]` 等；清單見[「兩個前端讀法不同的字」](gate-integrity.zh-Hant.md#兩個前端讀法不同的字)）、禁止依工具而異的前處理、`#pragma`、`#line`、`__VERIFIER_*`；未通過時 sanitizer、cbmc、inductive、wp、lean 一律不執行 |
| 14 | 專案設定不能讓不可信程式在無沙箱下執行 | `leanc.yaml` 中的 `allow_unsandboxed` 被忽略（並警告）；只有 `--allow-unsandboxed` 旗標能在無沙箱時執行測試；`sandbox: none` 會連同工具（編譯器、分析器、CBMC、Frama-C）一起關閉 bwrap，並使 sanitizer / lean 關卡 `SKIPPED`（`UNKNOWN`） |
| 15 | 符號連結 | `.leanc`、`.leanc/runs`、`.leanc/approvals` 不得為符號連結；`init` 與草案寫入都經 `Workspace`（拒絕 symlink） |
| 16 | 終端機與報告的文字 | 主控台、`report.md`、`verification.md`、`leanc.log` 把控制字元（換行與定位字元除外）顯示為 `\xNN`（`leanc.foundation.text.visible_controls`）；執行摘要的每個欄位與每則日誌訊息只佔一行，所以斷言文字不能在其中偽造 `STATUS` 行 |

## 沒有沙箱時

`detect_sandbox()` 會實際執行一次 bwrap 探測。若 bwrap 不存在或無法運作（例如容器內沒有 user
namespace），Lean C **不會假裝已啟用沙箱**：

* sanitizer 與 lean 關卡 `SKIPPED`，原因寫入報告 → 整體 `UNKNOWN`；
* 編譯、靜態分析、完整性、CBMC（包括 `inductive` 關卡）與 Frama-C/WP 仍會執行（它們不執行不受信任的程式；唯一的例外是 wp 關卡 PASS 之前以 E-ACSL 與 sanitizer 建置執行測試案例與 Lean C 產生的呼叫，
  那一步沒有沙箱就略過，assumptions 寫明原因），報告註明「no sandbox」；
* 只有明確傳入 `--allow-unsandboxed` 旗標時才會在無沙箱下執行測試（包括上述 wp 關卡的測試案例與呼叫；`leanc.yaml` 的同名設定會被忽略並警告），
  stderr 與報告中都會加上警告。**無沙箱時，不可信程式以你的使用者身分執行，可以讀取你能讀的一切**——包括
  leanc 父行程的 `/proc/<pid>/environ`（其中可能有 API key）與 `$LEANC_HOME/approval.key`——並可能修改
  快照。批准在每個形式化關卡（cbmc、inductive、wp、lean）前與結束時會重新檢查，但金鑰外洩後的偽造無法偵測；只應在可拋棄的環境中使用。

## 已知限制

* bubblewrap 不是虛擬機；核心漏洞可能逃逸。高風險環境請在獨立的容器或 VM 中執行，
  並維持 bwrap 作為第二層。
* `RLIMIT_CPU` 以行程為單位；`RLIMIT_NPROC` 在 bwrap 的 user namespace 中不可靠，因此行程數沒有硬上限。
  緩解：完整性關卡在物件層級拒絕 `fork`/`vfork`/`clone`/`posix_spawn`/`exec*`/`system`/`daemon` 匯入
  （函式指標取址也會產生匯入），未通過則不執行；整個沙箱受牆鐘逾時與 `--die-with-parent` 約束。
* 每個測試案例目錄在磁碟上；單一檔案上限 64 MB，但檔案數沒有上限（逾時前可寫入的量受時間限制）。
* 政策檢查是靜態文字規則（已去除註解與字串），可能被極端的巨集技巧繞過；真正的正確性防線是受保護的
  harness 與獨立驗證器，政策只是縱深防禦。
* （V2）C++ 完整性關卡以**名稱**判斷外部定義是否「由受保護標頭宣告」（demangle 後的每個名稱元件都出現在標頭中），
  而不是比對完整的宣告結構；例如標頭若有 `lc` 命名空間與 `push` 成員，自由函式 `lc::push(int)` 也會被接受。
  這不會產生 `main` 之前執行的程式碼或偽造測試結果，但比「確實是標頭宣告的成員」寬鬆。
* （V2）Lean 政策與 C/C++ 規則的 lexer 必須與編譯器的 lexer 一致（巢狀註解、raw/插值字串、數字分隔符…）。
  目前沒有發現可隱藏禁止記號的差異；對 C/C++ 而言，物件檔符號/section 檢查是對**編譯結果**的獨立後盾，
  對 Lean 而言，kernel + `leanchecker` + 公理檢查是後盾。這類 lexer 值得以差分模糊測試持續檢驗。
* （V2）WP 的 smoke test 在沒有任何 prover 於時限內證出矛盾時視為通過（這是 Frama-C 的語意）。時限固定為每個 smoke test、每個 prover 2 秒
  （`-wp-smoke-timeout 2`，Frama-C 的預設值），與 `wp.prover_timeout_s`、`--timeout-scale` 無關：prover 需要更久才能找到的矛盾，
  以及 prover 推不出的矛盾（例如需要數論論證才知道不可滿足的前置條件），都不會被發現，此時 `PROVED` 只是空洞成立。
  例如要求 9 個相異整數都落在 0..7 的契約，即使同時列出 Alt-Ergo、Z3 與 CVC5 也會得到 `PROVED`；此時沒有測試案例能滿足前置條件，
  assumptions 會寫明 `precondition NOT witnessed`（只是證據，不阻擋 PASS；受測程式碼在同一行程中執行，理論上能偽造這項證據，也能隱藏證明與執行結果的不一致）。
  為了不讓忙碌的機器削弱這項檢查，PASS 之前每個 prover 會以 4 秒 CPU 時間重做每個 smoke test（見 [spec-format.md](spec-format.md)）。
  忙碌的機器上，同樣的計算會多用一些 CPU 時間（量測到的最慢與最快相差約 1.6 倍），所以給的是 2 秒的兩倍。
  功能性目標仍然必須被證明為 Valid，逾時永遠不會讓目標通過。
* （V2）Frama-C 以自己的 libc 標頭取代系統標頭。程式碼中寫出的 `sizeof`、`_Alignof`、`offsetof` 會與 clang 核對（`sizeof(va_list)` 在 WP 中是 8，clang 是 24 → `TOOL_ERROR`），專案寫到的列舉常數的值與列舉型別也會核對（`IPPROTO_MAX`），
  但標註中的 `sizeof`、函式庫巨集的值與函式庫型別的寬度、有無號不比較（例如 `SOMAXCONN`、`clock_t`），相依於它們的錯誤函式可以得到 `PROVED`。
  指向不同物件的指標之間的比較與相減採用 WP 模型的值（例如兩個內容相同的字串字面值視為不同物件，clang 會把它們合併）。
  指向不同純量型別的指標（包括 `char *`）視為永不指向同一塊記憶體：`int f(char *c, short *s)` 寫入 `*c` 後，`*s` 不變會被證明，
  即使呼叫者讓 `c` 指向 `*s` 的位元組。`assumptions` 指明實際 libc、這類指標運算與這項假設。
  批准標頭中不實的 `const` 或 `pure` 屬性不會被發現：編譯器可以省略或合併這類呼叫，WP 則照函式本體證明。可編輯程式碼不得寫這兩個屬性。
* LeakSanitizer 失敗的 ownership trace 只是證據：受測程式碼執行在被追蹤的行程中，能偽造或隱藏證據（經由繼承的日誌檔案描述符
  附加行，關閉該描述符後重新開啟同一個編號，或在 stderr 輸出探針 / 寫入失敗 / 開啟失敗標記與形似 LSan 的行）。證據可能錯誤或缺漏，判定不受影響。
  追蹤執行期拒絕已存在或不是一般檔案的日誌路徑，並把日誌描述符移到程式通常會重用的範圍之上；來自第二個執行緒、一個以上的行程、
  繼承追蹤環境的程式映像第二次啟動，或被重入的執行期（訊號處理函式）的日誌會被拒絕。偵測不到的情況：測試驅動程式關閉日誌描述符後
  又取得同一個編號（dup2，或開啟大量描述符）、從不呼叫被追蹤程式碼或被追蹤配置函式的執行緒或子行程、去掉追蹤環境後程式映像的第二次啟動、在執行期閒置時
  執行的訊號處理函式。日誌寫入失敗只透過 stderr 標記回報：若受信任的驅動程式關閉或重導 stderr，而寫入恰好在行邊界失敗，
  被截短的日誌會被接受，其中缺少的洩漏只會得到「追蹤未記錄」的說明。這些都只影響證據，判定不受影響。
