# 官方 Cua Driver 在 Windows 的實測紀錄（2026-12-19）

查證日期：2026-12-19。Cua Driver 0.73.7，desktop（Windows 10.0.26300）、laptop（Windows 11 Home）。

**問題**：不經 `remote-access`／`device-access` 的自製 launcher，只用官方 `cua-driver` 指令和 mise 任務，在登入中的 Windows 桌面起、查、停 Driver，以及從 Linux 經 herdr 叫它，各自行不行。

**結論**：都可行，現行用法寫在 [Windows 本機 Cua Driver](../how-to/cua-windows.md)。下面是當時的原始結果。

## 本機（[dotfiles #491](https://github.com/henry5720/dotfiles/issues/491)）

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

## Linux → Windows（經 herdr，[dotfiles #492](https://github.com/henry5720/dotfiles/issues/492)）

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

## mise 任務（[dotfiles #493](https://github.com/henry5720/dotfiles/issues/493)）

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
