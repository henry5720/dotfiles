# 驗證：合併、部署與 Windows 實機清單

從 [`AGENTS.md`](../../AGENTS.md)〈怎麼驗證〉連過來；準備合併、安排受控部署、改到 Windows 會部署的檔案或照 spec 做事時讀。

## 合併前先選驗證項目

| 階段 | 要確認的事 | 不代表什麼 |
|---|---|---|
| 合併（merge） | source review 與需求核對完成；相關自動回歸與 CI 通過；相關實機項目已驗或符合下述後補條件 | 不授權對任何裝置 sync／apply |
| 部署（deploy） | 擁有人另行授權裝置、版本與操作範圍，完成備份／回復準備，再做受控驗收 | merge 或 CI 成功不代表日常配置已驗 |
| 發布（release） | 彙整實際版本、必要前提、驗證結果與未驗範圍，依發布要求決定是否可交付 | 已 merge 不等於可發布；尚未過的部署 gate 仍要保留 |

1. 每張 PR 列出改動的主要路徑、受影響裝置與相關測試；Windows 從下表選實機項目，並說明不適用的項目。字形、互動 shell 或 UI 與此次改動無關時，不綁成所有 Windows PR 的合併條件。
2. 以待合併 head 核對 source review、需求與相關自動回歸／CI；記錄 run head、實際 checkout 與測試對象版本。pending／未執行不算 pass，舊 head 的綠燈不能代替新 head。失敗 CI 不能靠後補實機豁免；已知不相關失敗也要附原因與證據，由擁有人明確決定如何處理，agent 不自行忽略。
3. 決定相關實機項目要在合併前完成，還是能移到受控部署驗收；按下一節記錄。PR 的 `## 驗證` 分列 PASS／FAIL／未驗及追蹤連結，條件未滿足就保留 gate，由人決定 merge。

### 哪些實機驗收可後補

**權限、登入 session、常駐服務、安全政策、資料破壞或難以回復的變更，以及主要路徑只能在真機驗或仍有未知高風險時，保留合併前實機 gate。** 有部分 CI 或可 `git revert`，不足以證明這些變更可後補。

字形、日常 PowerShell profile 相容性、企業環境適用性等，可在不涉及上述高風險且相關主要路徑已有自動證據時，交擁有人決定是否留到受控部署；不是預設低風險，也不表示安全政策改動可延期。後補必須全部具備：

- 擁有人明確接受未驗風險，追蹤 issue 保持 OPEN，指定負責人；PR 用 `Refs`，不讓 merge 自動關閉尚未完成的驗收 issue。
- 指定驗收裝置、範圍與完成期限；指定裝置、取得該次受控驗收部署授權並完成備份前，禁止任何部署，不能換台猜測。條件備齊後僅可做該次受控驗收部署；驗收通過前禁止擴散部署／正式發布，通過後仍依另行授權的範圍擴散。記錄實際 source／部署 SHA 與尚未驗的項目。
- 部署前備份將修改的持久設定，記錄原 bytes／hash 等必要回復依據與停止條件；驗收失敗即停止擴散，由擁有人確認回復，保留後續第三方修改。**`git revert` 只還原 repo commit，不等於還原已部署設定、服務狀態或資料。** 備份不得公開私人內容。
- 部署／驗收另取得授權；merge 不授權 agent 切日常 checkout、sync、apply 或操作桌面。驗完更新 issue 的 PASS／FAIL／未驗與證據，全部完成才關閉。

### 選擇例子

| PR | 選哪些項目／目前決定 |
|---|---|
| [Terminal selector PR475](https://github.com/henry5720/dotfiles/pull/475) | 主要選 selector 多候選／byte 冪等回歸與 Windows CI，再驗 Terminal UI 存檔穩定及相關互動 shell。擁有人已接受本次單次例外：先合通過 review／CI 的修正，實機後補由 [issue483](https://github.com/henry5720/dotfiles/issues/483) 追蹤；裝置未指定，部署仍被 gate 擋住，issue 不因 merge 關閉。 |
| [native 入口 PR482](https://github.com/henry5720/dotfiles/pull/482) | 選 compiler／Unicode TEMP／installer／生命週期與 MCP 協定回歸及相關 Windows CI，不因無關字形綁全部 UI 檢查；真 backend／企業政策另列未驗並按風險判斷 gate。既有 Windows full 失敗仍須解決，不能援用 PR475 後補例外，或只拿 native fixture 綠燈覆蓋。 |

PR475 是已獲准的個案；本節一般流程需經此文件 PR review 與 merge 才生效，不回溯改寫既有驗收證據或替其他 PR 自動解除 gate。

## Windows CI gate 的專用 PowerShell 測試

通用 `python3 -m unittest discover -s script/tests` 只收 `test_windows_ci_gate.py` 的跨平台靜態契約；這份測試不要求 PowerShell。三個真 PowerShell 測例放在 `windows_ci_gate_runtime.py`，不能把未執行算成通用測試通過：Windows workflow 會強制執行以下專用入口，連同靜態測試共四測，缺少 PowerShell 或 Python 時 CI 必須失敗，不自動安裝 runtime。

```powershell
python script/tests/windows_ci_gate_runtime.py
```

前提是 Python 3 與 `pwsh`（或 Windows PowerShell）已安裝、可從 PATH 找到。Linux 上若已有自行驗證過的 portable PowerShell，可用 `POWERSHELL_TEST_EXE=/絕對路徑/pwsh python3 script/tests/windows_ci_gate_runtime.py` 明確指定；缺 runtime 時專用入口 exit 2，不 skip。這是 CI 的 status／metadata 契約測試，不會連 desktop 或執行 production installer。

## PowerShell module guard 的專用 AST 測試

通用 Python discover 的 `test_windows.py` 不要求 PowerShell：只檢查固定 `ReadRegisteredPath` 宣告與接續的 module guard，不自製任意 PowerShell parser。宣告變動須同步 review 這份契約；真首 executable statement 的語意由專用入口驗：

```powershell
python script/tests/windows_module_guard_runtime.py
```

此入口不由一般 discover 收取，明確執行真 AST 八個正反例及全部渲染 Windows 腳本的 guard，缺 Python／PowerShell 就失敗（缺 PowerShell exit 2），不 skip。Windows workflow 兩個 job 都強制執行，paths 包含 helper、入口與相關通用測試。Linux 若已有驗證過的 portable PowerShell，可用 `POWERSHELL_TEST_EXE=/絕對路徑/pwsh python3 script/tests/windows_module_guard_runtime.py`；不自動下載 runtime。這是只解析、不執行受測 production 腳本的 gate，不能用通用靜態測試通過代替。

## Windows 實機清單

Windows 沒有容器可以跑 e2e。改到 Windows 會部署的檔案(白名單上的 target、`.chezmoiignore` 的 Windows 段、
config 樣板的 windows 分支)時:

1. 跑 `python3 -m unittest script/tests/test_windows.py`(`AGENTS.md`〈怎麼驗證〉的 discover 也會跑到),它在 Linux 上驗
   Windows 的選單、預設組合、部署哪些檔與腳本、渲染出什麼(腳本只渲染、不執行)
2. 改到 `home/` 的 PR 會自動跑 `.github/workflows/windows.yml`:在 Windows runner 上照 Runbook 從零
   `init --apply`(精簡、完整各一次),再跑下表「CI」欄標 ✅ 的項目,用 `gh pr checks` 看結果。
   ◐ 是 CI 只驗了一部分,剩下的那半還要實機
3. PR 的 `## 驗證` 段列出與變更相關、CI 未涵蓋的實機項目，依上節決定合併前 gate 或受控部署後補；不適用項目說明原因。能在已授權 Windows 環境下指令的項目由 agent 執行，互動登入與 agent session 仍由人做。

runner 測不到、一定要實機的情況(說明在 workflow 開頭):runner 的家目錄是全新的(沒有使用者自己的設定檔、
手寫的 `$PROFILE`、「文件」沒被 OneDrive 接管)、UAC 關著、Developer Mode 開著、pwsh 7、Git 與企業版 MSI 的 Chrome 預裝、
是 Windows Server 不是 Windows 11、沒有 WSL2 的 VM、沒有桌面可以看。

| # | 時機 | 在 Windows 上做 | 預期 | CI |
|---|---|---|---|---|
| 1 | 改到部署檔案或腳本 | `chezmoi apply` 後 `chezmoi diff` | 只有略過彙整 `zz-install-failed-summary.ps1`(`run_after_`,每次都列,ADR 0006) | ✅ |
| 2 | 改到 Documents／PowerShell profile 路徑 | `[Environment]::GetFolderPath('MyDocuments') -eq "$HOME\Documents"` | `True` | ✅ |
| 3 | 改到 shell／profile／提示列或其依賴 | 開 `pwsh`、`powershell`;再跑 `pwsh -c 'echo hi'` | 開 shell 印 fastfetch、提示列是 starship、沒有紅字、有 `z`;`pwsh -c` 只印 `hi` | ◐ 只驗 `-c` 只印 `hi`、找得到 starship |
| 4 | 改到執行政策或受其限制的腳本入口 | `Get-ExecutionPolicy -List` | 第一個不是 `Undefined` 的是 `RemoteSigned`、`Unrestricted` 或 `Bypass` | |
| 5 | 改到 Terminal／字型或相關 shell 選擇 | 開 Windows Terminal;設定 UI 存一次後 `chezmoi diff` | default 符合 Core 選擇規則（有效舊 default 保留原拼法），以實際 shell 查版本、不由 metadata 保證版本 7；starship 圖示不是方框;diff 只剩 `zz-install-failed-summary.ps1`(每次 apply 都跑的 run_after_) | |
| 6 | 改到 `.wslconfig` | `wsl --shutdown` 後在 WSL 跑 `nproc`、`free -g`、`wslinfo --networking-mode` | 跟 `.wslconfig` 一致 | |
| 7 | 改到 config 樣板、選裝工具表的 `rules`、選單 | `chezmoi init --prompt`(或 `tools`) | 出用途與選單,Windows 裝不了的標原因;git 身分不問;home repo 的位置沒存過才問;結束後 `chezmoi diff` 只剩 `zz-install-failed-summary.ps1` | ◐ 只驗不互動的 init |
| 8 | 改到 `.ps1` 腳本、`packages.yaml`、選裝工具表的 Windows 裝法、`mise-tools` | `chezmoi apply` 後 `mise ls`、`winget list --id <id> --exact` | 腳本沒有紅字、不會停在一半;勾的 CLI 在 `mise ls`、勾的 app 在 `winget list`;勾了裝不了的工具時最後列出略過與原因;裝失敗時 apply 照樣跑完、最後列在「這次裝失敗」,修好後再 apply 會重跑、不再列出 | ✅ |
| 9 | 改到 headless-chrome、playwright-cli 的 Windows 裝法 | 勾兩項後 apply;新開 `pwsh` 跑 `playwright-cli -s=t open https://example.com`、`playwright-cli -s=t snapshot`、`playwright-cli -s=t close` | 已經有 Chrome 的機器 winget 跳過;snapshot 讀得到 `Example Domain` | ◐ 只驗已經有企業版 MSI 的 Chrome 時 winget 跳過、`playwright-cli --version` 跑得起來 |
| 10 | 改到 coding agent 的安裝腳本 | 勾了那個 agent `chezmoi apply`,開新的 `pwsh` 與 `powershell` 跑 `claude --version`(以及那張新增的指令,例如 `codex --version`) | 兩個 shell 都印出版本 | ✅ |
| 11 | 改到 coding agent 的安裝腳本 | 再 `chezmoi apply` 一次,然後 `chezmoi diff` | 第二次沒有重新下載(腳本沒跑,或印「已安裝,跳過」);diff 只有略過彙整那支 | ✅ |
| 12 | 改到 agent 的設定檔 | 啟動 agent 一次、讓它寫過自己的設定檔,再 `chezmoi diff --exclude scripts` | 沒有輸出 | |
| 13 | 改到 agent-config | `skillshare status`;在 agent 裡打 `/` 與看 MCP 清單 | targets 已同步、Extras 到位;看得到 skill 與 MCP | ◐ 只驗 `skillshare status` |
| 14 | 改到 `register-herdr-server.ps1` | 勾 herdr 後 apply,登出再登入;`Get-CimInstance Win32_Process \| ? Name -like herdr*` 看 `server` 那行的 `SessionId`;桌面 terminal 跑 `herdr status`;別台 `herdr --machine <這台> workspace list` | 工作排程有 `herdr-server`;server 只有一個、`SessionId` ≥ 1;沒有多出視窗;`herdr status` 與 `--machine` 都連得上 | |

互動登入、實際開一個 agent session 要人做,agent 不代做。

`.gitattributes`(#204)加進來之前就 clone 的 Windows 機器,source 還是 CRLF。**這一次不要直接 `chezmoi update`**:
它是 pull 加 apply,pull 只重寫有變的檔,沒變的那些(`skillshare-pinned`、`codex-commit-attribution.md`…)還帶 `\r`,
apply 就會把 `\r` 寫進 skillshare 的 `config.yaml`、Codex 的 `developer_instructions`。先確認 `chezmoi git -- status` 是乾淨的,再:

```powershell
chezmoi git -- pull
chezmoi git -- rm --cached -r -q .
chezmoi git -- reset --hard
chezmoi apply
```

source 從 CRLF 變 LF,所有 `run_onchange_*.ps1` 的內容雜湊都會變,這次 apply 會各重跑一次(都是「已安裝就跳過」);
部署出去的一般檔(mise 設定、starship、PowerShell profile…)也改寫成 LF 一次。已經照順序做錯、`\r` 寫進去了的話,
補做重新 checkout 再 `chezmoi apply` 一次就恢復。

以下只用於擁有人另行授權的隔離驗收環境，不套用到日常已配置主機；先依上節完成範圍與備份／回復準備。

在 Windows 上測還沒 merge 的分支:`chezmoi init --branch <分支> henry5720`(已經裝過就
`chezmoi git -- checkout <分支>` 再 `chezmoi update`)。merge 後 `chezmoi git -- checkout main` 再
`chezmoi update` 換回來,不然那台會一直拉舊分支。

## 照 spec 做(`/implement-spec`)

照 spec 做(`/implement-spec`)時,每張 ticket 只跑單元測試(含 `test_render_snapshot.py` 的渲染快照,快照有變的格子逐格說明原因);
容器 e2e 三個目標、macOS workflow、Windows 實機清單,以及在這台跑 `chezmoi --source <integration worktree>/home diff`
(只看、不 apply:已經裝好的機器換到這個分支會被改到什麼),在 integration 分支所有 ticket 併完後各跑一次。依本文件挑出相關 Windows 實機項目；必要自動驗證與合併前實機 gate 通過、後補條件完整記錄後，才把 PR 標成 ready；ready 仍不授權 merge 或部署。
