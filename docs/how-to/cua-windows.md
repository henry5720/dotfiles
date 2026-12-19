# 在 Windows 本機按需使用官方 Cua Driver

只用官方 `cua-driver` 指令，在登入中的 Windows 桌面起、查、停 [Cua Driver](https://cua.ai/docs/cua-driver)，不經 `remote-access`／`device-access` 的自製 launcher。
下面的指令與結果是 2026-12-19 在 desktop、laptop 上用 Cua Driver 0.73.7 實測的（[dotfiles #491](https://github.com/henry5720/dotfiles/issues/491)）。

## 先確認

- 指令要在**登入桌面的那個 session、一般權限**跑：本機 PowerShell 視窗、RDP，或 windows-mcp 的 PowerShell 工具（它跑在桌面 session）。
  SSH 進來是 Session 0，起不了 Driver，見[〈從 SSH 呼叫〉](#從-ssh-呼叫)。
- Driver 已經用官方 installer 裝好。官方路徑是 `%LOCALAPPDATA%\Programs\Cua\cua-driver\bin\cua-driver.exe`，`bin` 是 junction，指到 `%USERPROFILE%\.cua-driver\packages\current`。
- 先看有沒有人已經起了：

  ```powershell
  $cua = "$env:LOCALAPPDATA\Programs\Cua\cua-driver\bin\cua-driver.exe"
  & $cua status            # 沒在跑：Cua Driver daemon is not running（exit 1）
  & $cua autostart status  # not-registered = 沒有登入自啟
  ```

  已經在跑就直接用，不要另起，也不要停別人的。

## 起、查、用、停

| 要做的事 | 指令 | 實測輸出 |
|---|---|---|
| 起（背景、指令會返回） | `Start-Process $cua serve -WindowStyle Hidden -PassThru` | 印出 PID；記下來，停的時候要用 |
| 查 | `& $cua status` | `Cua Driver daemon is running`、`socket: \\.\pipe\cua-driver`、`pid: <PID>`，exit 0 |
| 健康檢查 | `& $cua call health_report '{}'` | JSON，`overall` 是 `ok` 或 `degraded`，每項 `checks` 有 `pass`／`fail` |
| 用 | `& $cua call list_windows '{}'` 等，工具清單看 `& $cua list-tools` | JSON |
| 停（只停自己起的那個） | `& $cua stop --expected-pid <PID>` | exit 0；PID 不符時印 `daemon pid mismatch` 並 exit 1，不會停 |

官方的 `cua-driver serve` 是前景程式，關掉視窗就停；要開完視窗還留著，用上表的 `Start-Process`。
`Start-Process` 是 Windows 本身的作法，不是 Cua 文件寫的；只在 windows-mcp 的 PowerShell 工具裡驗過起它的 shell 結束後 Driver 還活著。從會在結束時清掉子程序的 launcher 起（[dotfiles #486](https://github.com/henry5720/dotfiles/issues/486) 那種），結果可能不同。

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
| 桌面已起好 Driver，SSH 裡 `status`／`call` | 只在 desktop 測：`status` 回 `daemon is starting`，`call` 回 `incompatible: ... os error 233`，叫不到。兩台的 SSH 都是提權的 administrator token |
| SSH 裡用官方路徑 `...\bin\cua-driver.exe` | 提權的 SSH 跟不過 junction，`Test-Path` 回 False；要用 `%USERPROFILE%\.cua-driver\packages\releases\<版本>\cua-driver.exe` |

官方文件說同一個帳號（`whoami /user` 的 SID 一樣）從 SSH 經 `\\.\pipe\cua-driver` 叫得到桌面上的 Driver（[Windows over SSH](https://cua.ai/docs/cua-driver/guides/vms-and-remote#windows-over-ssh)）。
desktop 上 SID 一樣但 SSH 是提權的，實測叫不到，症狀和官方還沒修的 [trycua/cua#4957](https://github.com/trycua/cua/issues/4957)（一般權限起的 Driver 拒絕同一帳號的提權 SSH）一致。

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

laptop 沒有能在桌面 session 跑指令的通道：windows-mcp 沒在跑，herdr 在跑但這次不能動，建排程工作又是持久設定。
要補驗，請人在 laptop 桌面開 PowerShell，照[〈起、查、用、停〉](#起查用停)跑一輪。

desktop 的 UI Automation 逾時這次沒查原因。截圖和視窗清單可用，但元件樹不完整時只能照截圖座標點。

## 更多

- [Operate Cua Driver](https://cua.ai/docs/cua-driver/guides/operate)：常駐、更新、停止
- [CLI：serve、stop、status、autostart](https://cua.ai/docs/cua-driver/reference/cli/serve-and-configure)
