# 在 Windows 本機按需使用官方 Cua Driver

只用官方 `cua-driver` 指令，在登入中的 Windows 桌面起、查、停 [Cua Driver](https://cua.ai/docs/cua-driver)，不經 `remote-access`／`device-access` 的自製 launcher。
下面的指令與結果是 2026-12-19 在 desktop、laptop 上用 Cua Driver 0.73.7 實測的（本機：[dotfiles #491](https://github.com/henry5720/dotfiles/issues/491)；Linux 遠端：[dotfiles #492](https://github.com/henry5720/dotfiles/issues/492)；mise 任務：[dotfiles #493](https://github.com/henry5720/dotfiles/issues/493)）。
常用的兩件事已經包成 mise 全域任務，見[〈用 mise 任務〉](#用-mise-任務)；其餘直接用官方指令。
跟 `remote-access`／`device-access` 舊入口的對照、哪些標了 Deprecated、怎麼退回，見[〈新舊入口對照〉](#新舊入口對照)。

## 先確認

- 指令要在**登入桌面的那個 session、一般權限**跑：本機 PowerShell 視窗、RDP，或 windows-mcp 的 PowerShell 工具（它跑在桌面 session）。
  SSH 進來是 Session 0，起不了 Driver，見[〈從 SSH 呼叫〉](#從-ssh-呼叫)；從 Linux 遠端用見[〈從 Linux 遠端用（經 herdr）〉](#從-linux-遠端用經-herdr)。
- Driver 已經用官方 installer 裝好。官方路徑是 `%LOCALAPPDATA%\Programs\Cua\cua-driver\bin\cua-driver.exe`，`bin` 是 junction，指到 `%USERPROFILE%\.cua-driver\packages\current`。
- 先看有沒有人已經起了：

  ```powershell
  $cua = "$env:LOCALAPPDATA\Programs\Cua\cua-driver\bin\cua-driver.exe"
  & $cua status            # 沒在跑：Cua Driver daemon is not running（exit 1）
  & $cua autostart status  # not-registered = 沒有登入自啟
  ```

  已經在跑就直接用，不要另起，也不要停別人的。

## 用 mise 任務

只包官方沒有的兩件事：背景起 Driver 並印出 PID，以及從 Linux 經那台的 herdr 跑官方指令。任務定義在 `home/dot_config/mise/conf.d/tasks.toml`，chezmoi 部署後在任何目錄都能跑。

| 在哪裡 | 要做的事 | 指令 | 結果 |
|---|---|---|---|
| Windows 桌面（PowerShell、herdr pane） | 起 | `mise -C $HOME run cua:up` | 印 `started pid: <PID>`，exit 0；已經在跑就印官方 `status` 和 `already running, not started by this task`，不另起 |
| Windows 桌面 | 查、停、用 | 官方 `cua-driver status`、`stop --expected-pid <PID>`、`call`，見[下一節](#起查用停) | 不包 |
| Linux | 起 | `mise -C $HOME run cua:remote desktop up` | 在 desktop 跑跟 `cua:up` 一樣的步驟，印 PID |
| Linux | 查 | `mise -C $HOME run cua:remote desktop ps` | 官方 `status` 的輸出和 exit code（在跑 0、沒在跑 1） |
| Linux | 停 | `mise -C $HOME run cua:remote desktop down <PID>` | 官方 `stop --expected-pid <PID>`；PID 對不上就不停，exit 1 |

- 主機（`desktop`、`laptop`）是 SSH alias，一定要給，沒給 mise 會報 `Missing required arg: <host>`。`down` 沒給 PID 或不是數字，不連線、exit 2。
- `cua:remote` 每次在那台開一個自己的 herdr workspace（`cua-up`、`cua-ps`、`cua-down`），跑完就關，不碰別人的 pane。起的 Driver 不跟著 workspace 關掉。
- 失敗時傳回非零 exit code。缺工具時說缺什麼，不會幫你裝：本機缺 `ssh`（exit 127）、那台叫不到 herdr（exit 1，附 SSH 的原始訊息）、那台找不到 `cua-driver.exe`（exit 127）。
- 跑錯平台會報錯、exit 2：Linux 上跑 `cua:up` 會提示改用 `cua:remote`，Windows 上跑 `cua:remote` 會提示改用 `cua:up`。
- 一次最多等 60 秒；超過就印 pane 最後 40 行、exit 1，workspace 照樣關掉。

## 起、查、用、停

| 要做的事 | 指令 | 實測輸出 |
|---|---|---|
| 起（背景、指令會返回） | `Start-Process $cua serve -WindowStyle Hidden -PassThru` | 印出 PID；記下來，停的時候要用 |
| 查 | `& $cua status` | `Cua Driver daemon is running`、`socket: \\.\pipe\cua-driver`、`pid: <PID>`，exit 0 |
| 健康檢查 | `& $cua call health_report '{}'` | JSON，`overall` 是 `ok` 或 `degraded`，每項 `checks` 有 `pass`／`fail` |
| 用 | `& $cua call list_windows '{}'` 等，工具清單看 `& $cua list-tools` | JSON |
| 停（只停自己起的那個） | `& $cua stop --expected-pid <PID>` | exit 0；PID 不符時印 `daemon pid mismatch` 並 exit 1，不會停 |

官方的 `cua-driver serve` 是前景程式，關掉視窗就停；要開完視窗還留著，用上表的 `Start-Process`。
`Start-Process` 是 Windows 本身的作法，不是 Cua 文件寫的；實測過 windows-mcp 的 PowerShell 工具、herdr pane 和 `mise run cua:up` 起的，起它的程序結束後 Driver 都還在。從會在結束時清掉子程序的 launcher 起（[dotfiles #486](https://github.com/henry5720/dotfiles/issues/486) 那種），結果可能不同。

已經在跑時再起一次，第二個會直接退出（exit 1），原本的不受影響：

```text
Cua Driver daemon is already running on \\.\pipe\cua-driver (pid 69212). Run `cua-driver stop` first.
```

Driver 被別的程式關掉（實測用 `Stop-Process -Force` 模擬）後，`status` 回 `not running`、`call` 回 `Start it with: cua-driver serve`，不會自己重起。`%LOCALAPPDATA%\cua-driver\cua-driver.pid` 會留著舊 PID，`status` 照樣判斷正確，不用手動刪。

## 從 SSH 呼叫

| 情況 | 結果 |
|---|---|
| SSH 裡 `cua-driver serve` | 起不來：`cannot create desktop runtime: ... requires an interactive Windows user session: running in Windows Session 0` |
| SSH 裡 `cua-driver doctor` | 可以跑，警告 `running in Session 0 (services)` |
| 桌面已起好 Driver，SSH 裡 `status`／`call`／`stop` | 叫不到：`status` 回 `daemon is starting`（exit 1），`call`、`stop` 回 `os error 233`。Driver 不受影響 |
| 官方的 `ssh <host> cua-driver mcp --socket \\.\pipe\cua-driver` | 一樣 `daemon transport error ... (os error 233)`，MCP 起不來 |
| SSH 裡用官方路徑 `...\bin\cua-driver.exe` | 提權的 SSH 跟不過 junction，`Test-Path` 回 False；要用 `%USERPROFILE%\.cua-driver\packages\releases\<版本>\cua-driver.exe` |

官方文件說同一個帳號（`whoami /user` 的 SID 一樣）從 SSH 經 `\\.\pipe\cua-driver` 叫得到桌面上的 Driver（[Windows over SSH](https://cua.ai/docs/cua-driver/guides/vms-and-remote#windows-over-ssh)）。
這兩台的 SSH 登入是提權的 administrator token，桌面上的 Driver 是一般權限，實測叫不到，就是官方還沒修的 [trycua/cua#4957](https://github.com/trycua/cua/issues/4957)。
修正在 [trycua/cua#8122](https://github.com/trycua/cua/pull/8122)，2026-12-19 還沒合併。用系統管理員身分起 Driver 可以繞過，但不採用。

## 從 Linux 遠端用（經 herdr）

在 #8122 合併以前，Linux 經 SSH 用 Driver 要繞過那台的 herdr：herdr server 由排程 `herdr-server` 起在登入的桌面（Session 1、一般權限），它的 pane 跑的 `cua-driver` 跟桌面上的 Driver 權限一致。SSH 只用來選機、送 herdr 指令、讀結果。

| 操作 | 直接 SSH | 經 herdr pane |
|---|---|---|
| 起（`serve`） | 不行：Session 0 被官方拒絕 | 可以 |
| 查有沒有在跑（`status`） | 只分得出有沒有：沒在跑回 `not running`；在跑回 `daemon is starting`，兩者都 exit 1，看不到 PID | 可以，回 PID |
| 讀 PID（`%LOCALAPPDATA%\cua-driver\cua-driver.pid` 加 `Get-Process -Id`） | 可以，但 Driver 被外部關掉時檔案會留著舊 PID，要再對 `Get-Process` | 同左 |
| `call`（`list_windows`、截圖…） | 不行：os error 233 | 可以 |
| 停（`stop --expected-pid`） | 不行：os error 233 | 可以 |
| 傳檔、讀輸出檔、刪暫存 | 可以（`scp`、`type`） | 不需要 |

`cua:remote`（見[〈用 mise 任務〉](#用-mise-任務)）就是照下面的步驟做；要跑任務沒包的指令（例如 `call`）時再手動做。

步驟（從 Linux，`<host>` 是 SSH alias，例如 `desktop`）：

1. 確認那台 herdr server 在登入的 session（[`herdr-workflow` 的 server.md](https://github.com/henry5720/agent-config/blob/main/skills/herdr-workflow/server.md)）：`SessionId` 是 1 以上。是 0 就停，不在 session 0 的 pane 裡試。
2. 開自己的 workspace，不用別人的 pane：

   ```bash
   ssh -n <host> "herdr workspace create --label cua-<任務> --no-focus"   # 記下 root_pane.pane_id
   ```

3. 把要跑的指令寫成 `.ps1`、`scp` 到那台，在 pane 裡跑，輸出用 `Set-Content -Encoding UTF8` 寫檔，再用 SSH 讀：

   ```bash
   ssh -n <host> "herdr pane run <pane> \"powershell -NoProfile -ExecutionPolicy Bypass -File <ps1 路徑>\""
   ssh -n <host> "type <輸出檔>"
   ```

   `.ps1` 內容照上面[〈起、查、用、停〉](#起查用停)。起的時候用 `Start-Process ... -PassThru` 把 PID 寫進輸出檔。
4. 做完停掉自己起的 Driver（`stop --expected-pid <PID>`），`herdr workspace close` 自己開的 workspace，刪掉傳過去的腳本和截圖。

注意：

- 起 Driver 要用 `Start-Process`。在 pane 裡前景跑 `cua-driver serve`，關掉那個 workspace，Driver 跟著停。用 `Start-Process` 起的，關掉起它的 workspace 之後還在。
- Windows PowerShell 5.1 會吃掉引數裡 JSON 的雙引號（`did not parse: key must be a string`）。JSON 改從 stdin 給：`'{"max_image_dimension":800}' | & $cua call get_desktop_state --screenshot-out-file <檔案>`。`'{}'` 沒有引號問題。
- 截圖用 `--screenshot-out-file` 存在那台，要看再 `scp` 回來，看完兩邊都刪。
- Orca 不當這條通道：它在 Windows 上要 app 開著才有。

### #8122 合併後改走官方 SSH MCP

下面都成立時，改用官方的 `ssh <host> <releases 路徑>\cua-driver.exe mcp --socket \\.\pipe\cua-driver`，不再經 herdr 呼叫：

1. [trycua/cua#8122](https://github.com/trycua/cua/pull/8122) 合併，且含修正的版本已發布、兩台都升級（`cua-driver --version`）。
2. 桌面上起好 Driver 後，直接 SSH 跑 `status` 回 `running` 和 PID、`call health_report '{}'` 成功、`stop --expected-pid` 停得掉。
3. 上面的 SSH MCP 指令能完成 `initialize` 和一次 `tools/call`。

起 Driver 仍要在桌面 session（SSH 的 `serve` 被官方拒絕，跟 #4957 無關），所以即使改走 SSH MCP，「起」還是經 herdr，或由擁有人決定開[登入自啟](#登入自啟)。

## 新舊入口對照

舊入口是 agent-config 裡 skill 附帶的 `remote-access`、`device-access` CLI。兩邊起的都是同一支官方 `cua-driver`，差在怎麼叫到它。
2026-12-19 判定（[dotfiles #494](https://github.com/henry5720/dotfiles/issues/494)）：Windows 本機的舊入口已經有替代，標 Deprecated；從 Linux 的舊入口因為 `call` 還沒有替代，整組保留。
Deprecated 只是在 `--help`、skill 和文件上標字，行為沒改、仍然能用；正式移除另開 ticket。

| 在哪裡 | 動作 | 新入口（先用） | 舊入口 | 舊入口狀態 |
|---|---|---|---|---|
| 任何一台 | 找有哪些操作 | `mise -C $HOME tasks ls --global --json` | `device-access devices`（離線名錄，不只 CUA） | 保留 |
| Windows 桌面 | 起 | `mise -C $HOME run cua:up` | `device-access up cua --local`（`remote-access` 同名） | Deprecated |
| Windows 桌面 | 查、停、用 | 官方 `cua-driver status`、`stop --expected-pid <PID>`、`call` | `device-access ps\|down\|call cua --local` | Deprecated |
| Linux | 起、查、停 | `mise -C $HOME run cua:remote <host> up\|ps\|down <PID>` | `remote-access up\|ps\|down cua <host>` | 保留：舊 `call` 要先用舊 `up` |
| Linux | `call`（視窗清單、點擊、截圖） | 沒有一行指令：照[〈從 Linux 遠端用（經 herdr）〉](#從-linux-遠端用經-herdr)手動 | `remote-access call cua <host> <tool> '<json>' [--screenshot <檔>]`（`device-access` 同名） | 保留：沒有替代 |

能力和限制的差別：

| 項目 | 新入口 | 舊入口 |
|---|---|---|
| 要什麼才能用 | chezmoi 部署的 mise 任務；遠端那台的 herdr | agent-config 的 skill；私人 `services.yaml` 裡的 `cua`（本機還要 `cua.local_windows: true`）；遠端那台的 herdr |
| 遠端那台的 herdr workspace | 每次開 `cua-up`／`cua-ps`／`cua-down`，跑完就關 | `remote-access-cua` 一直開著，`down` 才關 |
| 查狀態 | 官方 `status`：在不在跑、PID | 只跑 `health_report` 的 3 項，印分類 |
| 停 | 只停 PID 對得上的那個，PID 由 `up` 印出 | 只停自己紀錄裡的那個，不用記 PID |
| 截圖回到 Linux | 自己 `scp` | `call --screenshot <檔>` 直接存到 Linux |
| 從原生 Windows 的 launcher 起 | 不經 launcher，`cua:up` 結束後 Driver 還在（實測） | `up cua --local` 經 launcher 起，launcher 結束時可能把 Driver 一起清掉（[dotfiles #486](https://github.com/henry5720/dotfiles/issues/486)，CI 重現） |

兩條入口不要混著停：新入口 `down <PID>` 會停掉 PID 對得上的 Driver，不管是誰起的；舊入口 `down` 只停自己紀錄裡的，新入口起的它不會停。換入口前，先用起它的那條入口停掉。

實際使用結果：desktop 本機和 Linux → desktop 都實測過（見[〈實測結果〉](#實測結果2026-12-19)）；laptop 照擁有人的決定採用 desktop 的結果，只做過只讀的 `ps`。

### 退回舊入口

舊指令都還在、行為沒變，直接用就好（要那台已部署 agent-config 的 skill 和私人 `services.yaml`）。要讓人和 agent 回到舊入口優先：

| repo | 改了哪裡 | 怎麼退 |
|---|---|---|
| dotfiles | `home/dot_config/mise/conf.d/tasks.toml` 的〈2. cua〉段（[#493](https://github.com/henry5720/dotfiles/issues/493)）；這份文件（#491～#494） | 刪掉那段任務再 `chezmoi apply`；已經起的 Driver 不受影響 |
| agent-config | `skills/windows-access/cua.md`、`skills/windows-access/SKILL.md`、`skills/device-access/SKILL.md`（[agent-config #199](https://github.com/henry5720/agent-config/issues/199)）；`skills/remote-access/SKILL.md`、`docs/skills/device-access.md`、`docs/skills/script-inventory.md` 和兩支 CLI 的 `--help` 文字（#494） | `git revert` 這兩張 ticket 的 commit（SHA 在各 issue 的關單留言），再 `skillshare sync` |

## 登入自啟

官方的常駐作法是 `cua-driver autostart enable`：建一個登入時啟動的排程工作（`cua-driver-serve`，LogonType Interactive），要在桌面或 RDP 跑，不能從 SSH。
適用：沒有人坐在那台、要讓 SSH 或別的 agent 隨時叫得到。代價是每次登入都會起 Driver，`stop` 之後下次登入又會起來。
兩台目前都是 `not-registered`，這次沒有開。要開由擁有人決定；關掉用 `cua-driver autostart disable`。

## 實測結果（2026-12-19）

| 項目 | desktop（Windows 10.0.26300） | laptop（Windows 11 Home） |
|---|---|---|
| 版本、登入自啟 | 0.73.7，`not-registered`；`serve` 提示有 0.77.0，沒升級 | 0.73.7，`not-registered` |
| 開始前狀態 | 沒有 Driver 程序、沒有 pipe | 沒有 Driver 程序；有 12-17 留下的 `cua-driver.pid`（程序已不在） |
| 桌面 session 起 → 返回後還在 | 通過（PID 69212，起它的 shell 已結束） | 沒驗：見下 |
| `status`／`health_report` | 通過；`overall: degraded`，`ax_capability` fail（UI Automation 超過 4000ms），截圖 pass | 沒驗 |
| `list_windows`／`get_window_state` | 列出 26 個視窗；「設定」視窗的元件樹是空的（UIA provider 沒回應），截圖可用 | 沒驗 |
| 重複起不接管 | 通過 | 沒驗 |
| `stop --expected-pid` | PID 錯不停、PID 對停掉 | 沒驗 |
| 外部關掉後如實回報、不重起 | 通過 | 沒驗 |
| SSH（Session 0）起 Driver | — | 官方拒絕，見上表 |
| 收尾 | 自己起的都停了，沒有殘留程序 | 沒有起任何 Driver |

laptop 的桌面 session 沒有另外驗：擁有人 2026-12-19 決定採用 desktop 的結果（兩台都是 Windows 11、環境相近）。

desktop 的 UI Automation 逾時這次沒查原因。截圖和視窗清單可用，但元件樹不完整時只能照截圖座標點。

### Linux → Windows（經 herdr，[dotfiles #492](https://github.com/henry5720/dotfiles/issues/492)）

| 項目 | desktop | laptop |
|---|---|---|
| herdr server | 排程 `herdr-server` 起的，Session 1；pane 裡 `IsInRole('Administrators')` = False | Session 1，pane 一般權限（沒起它，原本就在跑） |
| 開始前 | `status` not running、`autostart` not-registered | 同左，只做這一次只讀 `status` |
| pane 裡 `Start-Process` 起 → 關掉那個 workspace | 通過：PID 27380，關掉後仍 running | 沒驗 |
| pane 裡 `status`、`health_report` | 通過；這次 `overall: ok`（`ax_capability` pass） | 沒驗 |
| pane 裡 `list_windows`、`get_desktop_state` 截圖 | 通過：11 個視窗；800×450 PNG，`scp` 回 Linux 打得開 | 沒驗 |
| 直接 SSH：`status`／`call`／`stop`／官方 SSH MCP | 都是 os error 233（`status` 回 `daemon is starting`）；讀 pid 檔與 `Get-Process` 可以 | 沒驗 |
| pane 裡 `stop --expected-pid` | PID 錯不停、PID 對停掉，之後 `status` not running | 沒驗 |
| pane 裡前景 `serve` → 關掉 workspace | Driver 跟著停 | 沒驗 |
| 收尾 | 自己起的 Driver 都停了；自己開的 workspace 關了，只剩原本的 `code`；暫存刪了 | 自己開的 workspace 關了、暫存刪了 |

### mise 任務（[dotfiles #493](https://github.com/henry5720/dotfiles/issues/493)）

任務檔沒有 `chezmoi apply`：Linux 用暫時的 `MISE_CONFIG_DIR` 跑 repo 裡的任務檔；Windows 把任務檔放到 desktop 的暫存目錄，在自己開的 herdr pane 裡用暫時的 `MISE_CONFIG_DIR` 跑，驗完刪掉。

| 項目 | desktop | laptop |
|---|---|---|
| Windows：`mise -C $HOME tasks ls --global --json` | 列出 `cua:up`、`cua:remote`，`global` 為 True（mise 2026.11.12、PowerShell 5.1） | 沒驗 |
| Windows：`cua:up` → mise 返回後 | 通過：PID 72940，`status` running | 沒驗 |
| Windows：再關掉起它的 workspace | 通過：上層程序已結束，Driver 仍 running | 沒驗 |
| Windows：第二次 `cua:up` | 印官方 `status` 和 `already running ...`，exit 0，沒有另起 | 沒驗 |
| Windows：找不到 `cua-driver.exe`（把 `LOCALAPPDATA` 指到不存在的目錄模擬） | 印 `missing cua-driver: ...`，exit 127 | 沒驗 |
| Linux：`cua:remote <host> ps`（沒在跑） | `not running`，exit 1 | 同左（只做這一次只讀對照） |
| Linux：`up` → `ps` | PID 23620，`ps` 回同一個 PID，exit 0 | 沒驗 |
| Linux：已在跑時再 `up` | 不另起，exit 0 | 沒驗 |
| Linux：`down 1`（PID 錯） | `daemon pid mismatch (expected 1, found 23620)`，exit 1，Driver 還在 | 沒驗 |
| Linux：外部關掉（`taskkill /F`）後 `ps` | `not running`，exit 1，之後沒有被重起 | 沒驗 |
| Linux：`up` → `down <PID>` → `ps` | 停掉，exit 0；`ps` not running | 沒驗 |
| Linux：主機名錯 | SSH 原始訊息加「開 herdr workspace 失敗」，exit 1 | — |
| 收尾 | 自己起的 Driver 都停了；自己開的 workspace 都關了，只剩原本的 `code`；暫存刪了 | 自己開的 workspace 關了 |

laptop 照擁有人 2026-12-19 的決定採用 desktop 的結果。

## 更多

- [Operate Cua Driver](https://cua.ai/docs/cua-driver/guides/operate)：常駐、更新、停止
- [CLI：serve、stop、status、autostart](https://cua.ai/docs/cua-driver/reference/cli/serve-and-configure)
