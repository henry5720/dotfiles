# 在 Windows 本機按需使用官方 Cua Driver

只用官方 `cua-driver` 指令，在登入中的 Windows 桌面起、查、停 [Cua Driver](https://cua.ai/docs/cua-driver)，不經 `remote-access`／`device-access` 的自製 launcher。
下面的指令與結果是 2026-12-19 在 desktop、laptop 上用 Cua Driver 0.73.7 實測的（本機：[dotfiles #491](https://github.com/henry5720/dotfiles/issues/491)；Linux 遠端：[dotfiles #492](https://github.com/henry5720/dotfiles/issues/492)；mise 任務：[dotfiles #493](https://github.com/henry5720/dotfiles/issues/493)）。
逐項實測結果見[實測紀錄](../research/cua-driver-windows.md)。
從 Linux 用的那條已經包成 mise 全域任務 `cua:remote`，見[〈用 mise 任務〉](#用-mise-任務)；Windows 本機直接用官方指令。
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

只包官方沒有的事：從 Linux 經那台的 herdr 管 Driver。Driver 在那台 herdr 裡 label 為 `cua` 的 workspace 前景跑，關掉這個 workspace 就收乾淨，不用記 PID。任務定義在 `home/dot_config/mise/conf.d/tasks.toml`，chezmoi 部署後在任何目錄都能跑。
Windows 本機沒有任務，直接用官方指令，見[下一節](#起查用停)。

| 要做的事 | 指令 | 結果 |
|---|---|---|
| 起 | `mise -C $HOME run cua:remote desktop up` | 開 `cua` workspace，在裡面前景跑 `cua-driver serve`，等官方 `status` 回 running 才返回；workspace 留著，herdr 裡看得到 |
| 查 | `mise -C $HOME run cua:remote desktop ps` | 官方 `status` 的輸出（在跑 0、沒在跑 1），加一行 `cua` workspace 開著或沒有 |
| 停 | `mise -C $HOME run cua:remote desktop down` | 關 `cua` workspace，確認 `status` 回 not running |
| 呼叫工具 | `mise -C $HOME run cua:remote desktop call list_windows '{}' [--screenshot <檔>]` | 官方 `call` 的輸出和 exit code；`--screenshot` 把截圖存到 Linux 的 `<檔>` |

- 主機（`desktop`、`laptop`）是 SSH alias，一定要給，沒給 mise 會報 `Missing required arg: <host>`。
- `up` 遇到的兩種已有的情況：`cua` workspace 已經開著且 Driver 在跑，不重開，印 `status`（最多等 15 秒；沒在跑就關掉這個空的 workspace 重開）；Driver 在跑但不在 `cua` workspace 裡（別人起的），不接管，印 `already running, not started by this task`。
- `down` 只關 label 剛好是 `cua` 的 workspace。找不到就什麼都不動、exit 1，提示可能是別人起的 Driver，要自己用官方 `stop --expected-pid <PID>` 判斷。關完 Driver 還在跑（同時有別人起的）也 exit 1，不會去停它。
- `call` 的工具名只收英數字和 `_`，不合就不連線、exit 2；JSON 可省略（當 `{}`），一律從 stdin 傳給官方 `call`（PowerShell 5.1 會吃掉引數裡的引號），JSON 裡的單引號（含彎單引號）任務會幫你跳脫。
- `call` 的輸出由那台寫成暫存檔，再用 `ssh type` 讀回、讀完刪掉，所以 `get_window_state` 的長元件樹不會被截斷。`--screenshot` 是官方 `--screenshot-out-file` 存在那台，再 `scp` 回來並刪掉那台的檔；只能用在 `call`。
- `ps`、`call`，以及 `up`、`down` 裡查 `status` 的步驟，每次開一個臨時 workspace（`cua-ps`、`cua-up`、`cua-down`、`cua-call`），跑完就關。只有 `cua` 這個 workspace 會留著。
- 失敗時傳回非零 exit code，說是哪一段壞，不會幫你裝或起：本機缺 `ssh`（exit 127）、SSH 連不上（exit 1）、那台沒有 herdr（exit 127）、
  那台的 herdr server 沒在跑（exit 1）、官方路徑和 PATH 上都找不到 `cua-driver`（exit 127，訊息列出找過的路徑）。
- 在 Windows 上跑 `cua:remote` 會報錯、exit 2，提示直接用官方 `cua-driver serve`。
- 每個查 `status` 的步驟最多等 60 秒（`call` 120 秒，desktop 實測 `list_windows`、`get_desktop_state`、約 600KB 的 `get_window_state` 都在 10 秒內，點擊類沒量過）；`up` 等 Driver 起來最多 15 秒。超過就印 pane 最後 40 行、exit 1，臨時 workspace 照樣關掉（`up` 連 `cua` workspace 也關）。
  結果不確定時（`call` 的暫存檔可能還留在那台的 `%TEMP%\cua-call-*`），用 `cua:remote <host> ps` 確認。讀回的輸出找不到開頭標記時會說輸出被截斷，exit code 仍照實際結果。
- herdr server 重啟後會還原 `cua` workspace，但裡面是空的 shell，Driver 不會回來（2026-12-29 desktop 重新登入後看到的）。直接 `up` 就會關掉重開。

## 起、查、用、停

| 要做的事 | 指令 | 實測輸出 |
|---|---|---|
| 起（前景，這個視窗被佔住） | `& $cua serve` | 一直跑；`Ctrl+C` 或關掉分頁就停。已經在跑時第二個會自己退出，見下 |
| 查 | `& $cua status` | `Cua Driver daemon is running`、`socket: \\.\pipe\cua-driver`、`pid: <PID>`，exit 0 |
| 健康檢查 | `& $cua call health_report '{}'` | JSON，`overall` 是 `ok` 或 `degraded`，每項 `checks` 有 `pass`／`fail` |
| 用 | `& $cua call list_windows '{}'` 等，工具清單看 `& $cua list-tools` | JSON |
| 停（別的視窗起的、要自己判斷時） | `& $cua stop --expected-pid <PID>` | exit 0；PID 不符時印 `daemon pid mismatch` 並 exit 1，不會停。PID 看 `status` |

官方的 `cua-driver serve` 是前景程式，關掉視窗就停，不另包任務：重複啟動官方自己會擋，收的時候 `Ctrl+C` 或關分頁就好。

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

`cua:remote`（見[〈用 mise 任務〉](#用-mise-任務)）就是照下面的步驟做；要跑任務沒包的官方指令時再手動做。

步驟（從 Linux，`<host>` 是 SSH alias，例如 `desktop`）：

1. 確認那台 herdr server 在登入的 session（[`herdr-sop` 的 server.md](https://github.com/henry5720/agent-config/blob/main/skills/herdr-sop/server.md)）：`SessionId` 是 1 以上。是 0 就停，不在 session 0 的 pane 裡試。
2. 開自己的 workspace，不用別人的 pane：

   ```bash
   ssh -n <host> "herdr workspace create --label cua-<任務> --no-focus"   # 記下 root_pane.pane_id
   ```

3. 把要跑的指令寫成 `.ps1`、`scp` 到那台，在 pane 裡跑，輸出用 `Set-Content -Encoding UTF8` 寫檔，再用 SSH 讀：

   ```bash
   ssh -n <host> "herdr pane run <pane> \"powershell -NoProfile -ExecutionPolicy Bypass -File <ps1 路徑>\""
   ssh -n <host> "type <輸出檔>"
   ```

   `.ps1` 內容照上面[〈起、查、用、停〉](#起查用停)。
4. 做完 `herdr workspace close` 自己開的 workspace（前景跑的 Driver 跟著停），刪掉傳過去的腳本和截圖。

注意：

- Driver 在 pane 裡前景跑，關掉那個 workspace，Driver 跟著停（desktop 實測：`tasklist` 找不到 `cua-driver.exe`，`status` 回 not running）。這就是 `cua:remote` 用 workspace 當 Driver 壽命的依據。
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
2026-12-19 判定（[dotfiles #494](https://github.com/henry5720/dotfiles/issues/494)）：Windows 本機的舊入口已經有替代，標 Deprecated（當時的替代是 `cua:up`，[dotfiles #500](https://github.com/henry5720/dotfiles/issues/500) 移除後，替代改成官方 `cua-driver serve`）；從 Linux 的舊入口原本因為 `call` 還沒有替代而保留，[dotfiles #497](https://github.com/henry5720/dotfiles/issues/497) 加了 `cua:remote call` 之後也標 Deprecated。
Deprecated 只是在 `--help`、skill 和文件上標字，行為沒改、仍然能用；正式移除另開 ticket。

| 在哪裡 | 動作 | 新入口（先用） | 舊入口 | 舊入口狀態 |
|---|---|---|---|---|
| 任何一台 | 找有哪些操作 | `mise -C $HOME tasks ls --global --json` | `device-access devices`（離線名錄，不只 CUA） | 保留 |
| Windows 桌面 | 起 | 官方 `cua-driver serve`（前景） | `device-access up cua --local`（`remote-access` 同名） | Deprecated |
| Windows 桌面 | 查、停、用 | 官方 `cua-driver status`、`stop --expected-pid <PID>`、`call` | `device-access ps\|down\|call cua --local` | Deprecated |
| Linux | 起、查、停 | `mise -C $HOME run cua:remote <host> up\|ps\|down` | `remote-access up\|ps\|down cua <host>` | Deprecated |
| Linux | `call`（視窗清單、點擊、截圖） | `mise -C $HOME run cua:remote <host> call <tool> '<json>' [--screenshot <檔>]` | `remote-access call cua <host> <tool> '<json>' [--screenshot <檔>]`（`device-access` 同名） | Deprecated |

能力和限制的差別：

| 項目 | 新入口 | 舊入口 |
|---|---|---|
| 要什麼才能用 | chezmoi 部署的 mise 任務；遠端那台的 herdr | agent-config 的 skill；私人 `services.yaml` 裡的 `cua`（本機還要 `cua.local_windows: true`）；遠端那台的 herdr |
| 遠端那台的 herdr workspace | `up` 開 `cua` 前景跑 Driver，`down` 關；`ps`、`call` 用臨時 workspace，跑完就關 | `remote-access-cua` 一直開著，`down` 才關 |
| 查狀態 | 官方 `status`：在不在跑、PID | 只跑 `health_report` 的 3 項，印分類 |
| 停 | 關 `cua` workspace，只收自己起的；別人起的 Driver 不碰 | 只停自己紀錄裡的那個 |
| 截圖回到 Linux | `call --screenshot <檔>`，任務幫你 `scp` 回來並刪掉那台的檔 | `call --screenshot <檔>` 直接存到 Linux |
| 從原生 Windows 的 launcher 起 | 不經 launcher，前景跑官方 `serve` | `up cua --local` 經 launcher 起，launcher 結束時可能把 Driver 一起清掉（[dotfiles #486](https://github.com/henry5720/dotfiles/issues/486)，CI 重現） |

兩條入口不要混著停：新入口 `down` 只關 `cua` workspace，舊入口 `down` 只停自己紀錄裡的，彼此起的都不會停。換入口前，先用起它的那條入口停掉。

實際使用結果：desktop 本機和 Linux → desktop 都實測過（見[實測紀錄](../research/cua-driver-windows.md)）；laptop 照擁有人的決定採用 desktop 的結果，只做過只讀的 `ps`。

### 退回舊入口

舊指令都還在、行為沒變，直接用就好（要那台已部署 agent-config 的 skill 和私人 `services.yaml`）。要讓人和 agent 回到舊入口優先：

| repo | 改了哪裡 | 怎麼退 |
|---|---|---|
| dotfiles | `home/dot_config/mise/conf.d/tasks.toml` 的〈2. cua〉段（[#493](https://github.com/henry5720/dotfiles/issues/493)、[#500](https://github.com/henry5720/dotfiles/issues/500)）；這份文件（#491～#494） | 刪掉那段任務再 `chezmoi apply`；已經起的 Driver 不受影響 |
| agent-config | `skills/windows-sop/cua.md`、`skills/windows-sop/SKILL.md`、`skills/device-access/SKILL.md`（[agent-config #199](https://github.com/henry5720/agent-config/issues/199)）；`skills/remote-access/SKILL.md`、`docs/skills/device-access.md`、`docs/skills/script-inventory.md` 和兩支 CLI 的 `--help` 文字（#494） | `git revert` 這兩張 ticket 的 commit（SHA 在各 issue 的關單留言），再 `skillshare sync` |

## 登入自啟

官方的常駐作法是 `cua-driver autostart enable`：建一個登入時啟動的排程工作（`cua-driver-serve`，LogonType Interactive），要在桌面或 RDP 跑，不能從 SSH。
適用：沒有人坐在那台、要讓 SSH 或別的 agent 隨時叫得到。代價是每次登入都會起 Driver，`stop` 之後下次登入又會起來。
兩台目前都是 `not-registered`，這次沒有開。要開由擁有人決定；關掉用 `cua-driver autostart disable`。

## 更多

- [Operate Cua Driver](https://cua.ai/docs/cua-driver/guides/operate)：常駐、更新、停止
- [CLI：serve、stop、status、autostart](https://cua.ai/docs/cua-driver/reference/cli/serve-and-configure)
