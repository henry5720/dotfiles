# Orca 裝在 Windows，repo 用 UNC 路徑註冊在 WSL

Orca 接手 worktree 和 agent 編排後，有幾個設定看起來不一致：Orca 裝在 Windows、執行卻在 WSL，
repo 路徑寫成 `\\wsl.localhost\…`，全域 shell 還是 `powershell.exe`。agent 看到容易想「修正」它們。
這份 ADR 記為什麼這樣設，改之前先確認理由還成立。步驟見 [Orca 接 WSL 的 repo](../how-to/orca-wsl.md)，
結論是 2026-07-28 對 Orca 1.4.159 的原始碼和實機查的。

決定：

- **Orca 裝在 Windows，terminal 和 agent 跑在 WSL。** Windows 原生 + WSL 執行是官方文件列的支援組合。
- **repo 用 UNC 路徑註冊**（`\\wsl.localhost\<DISTRO>\home\<WSL_USER>\code\<REPO>`），不用 `D:\…`、不用 SSH。
- **全域 `terminalWindowsShell` 維持 `powershell.exe`。** repo 在 WSL 時 Orca 自動開 `wsl.exe`。
- **寫 code 留在 VS Code**，Orca 只做 worktree、agent、diff review、預覽。

換機器時要重做的只有設定那幾項，其他是 Orca 寫死的：

| 行為 | 誰決定 | 換機器要重設 |
|---|---|---|
| repo 在 WSL 就開 `wsl.exe`、`cd` 到專案、補 `~/.local/bin` 到 PATH | Orca 原始碼 | 不用 |
| 用哪個 distro | `orca-data.json` 的 `terminalWindowsWslDistro` | 要 |
| agent 跑在 WSL | `orca-data.json` 的 `localAccountRuntime`、`localWindowsRuntimeDefault` | 要 |
| repo 走 UNC | `orca-data.json` 的 `repos[].path`，每個 repo 一次 | 要 |
| 全域 shell | `orca-data.json` 的 `terminalWindowsShell`，維持預設 | 不用 |

## Considered Options

| 做法 | 結果 | 為什麼 |
|---|---|---|
| Orca 裝在 WSL，用 `orca serve` 跑 server、Windows 開 client | 不選 | headless 模式還是 open 的 feature request（#4280、#4501）；desktop client 建 agent 失敗（#10553）、web client 不能幫本機 workspace 開 terminal（#9047）、headless 重開會清掉註冊的專案（#10756） |
| Orca 裝在 Windows，執行在 WSL | **選** | 官方支援；WSL 的開發環境加上 Windows 的 GPU 瀏覽器和桌面自動化 |
| repo 用 `D:\…` 註冊 | 不選 | Orca 翻成 `/mnt/d/…`，worktree 落在 NTFS，node_modules 這種量的跨檔案系統 I/O 很慢，還會被 Defender 逐檔掃（#9139） |
| repo 用 SSH 連 WSL 註冊 | 不選 | `computeWorkspaceRoot()` 靠 `parseWslPath()` 認出 UNC 才把 worktree 建在 WSL 的 `~/orca/workspaces`；走 SSH 時路徑是 POSIX，認不出來，WSL 被當成遠端主機，少了這個處理 |
| repo 用 UNC 註冊 | **選** | worktree 建在 ext4，terminal 自動開 WSL shell；原始碼註解寫明這就是 WSL 的設計 |
| 全域 shell 改成 `wsl.exe` | 不選 | 多餘：shell 解析順序是專案 runtime → 分頁指定 → repo 在 WSL 就 `wsl.exe` → 全域設定，第三步就決定了。改全域會讓 Windows 的專案也開 WSL；不改還順便繞過不能每個專案設 shell（#5111） |
| 讓 agent 用 Windows 的 PowerShell | 不選 | Windows 內建是 PowerShell 5.1，沒有 `&&`、`\|\|`、`??`，LLM 產的指令幾乎都用 `cmd1 && cmd2`；專案的 npm script 也常有 `rm`、`VAR=… cmd` 這種只在 POSIX 能跑的寫法 |
| 只用 Orca 寫 code | 不選 | Orca 沒有 language server：沒有 TS 型別提示、跨檔跳定義和 rename、存檔跑 ESLint、debugger |

## 原始碼出處

[stablyai/orca](https://github.com/stablyai/orca)：

| 檔案 | 管什麼 |
|---|---|
| `src/shared/local-windows-terminal-runtime.ts` | shell 解析順序（`resolveLocalWindowsTerminalShellOverrideForTab()`） |
| `src/main/providers/windows-shell-args.ts` | `wsl.exe` 的啟動參數、`cd`、補 PATH、路徑翻譯 |
| `src/main/ipc/worktree-logic.ts` | `computeWorkspaceRoot()`：WSL 的 worktree 建在 `~/orca/workspaces` |
| `src/main/ipc/worktree-base-directory-watch-targets.ts` | WSL 不監看 worktree 目錄 |
| `src/main/skills/skill-discovery-target.ts` | skill 掃 WSL 還是 Windows |
| `src/main/skills/skill-discovery-sources.ts` | skill 掃哪些目錄 |
| `src/main/wsl-bash-command.ts` | 指令為什麼包成 base64 |
| `src/renderer/src/components/sidebar/AddProjectFromFolderDialog.tsx` | Add Project 只有 local folder 和 SSH 兩種 |

`wsl.exe` 的 cwd 有兩層：Windows 的 `CreateProcess` 不能用 Linux 路徑當 cwd，所以 Windows 程序從 Windows 家目錄起，
再由 shell 自己 `cd` 到專案。連磁碟代號都解析不出時才退到 `/mnt/c`。官網只寫「launches through `wsl.exe -d <distro>`」，這些只在原始碼裡。

## 代價

- **WSL 在 Orca 是次等的。** 官方在 #8286 說 project 一定是 Windows 那邊的東西，路徑轉換類的問題會持續出現，見工具文件的[坑](../tools/orca.md#坑)。
- **worktree 只能用 Orca 管。** WSL 不監看 worktree 目錄，外面建、刪的 Orca 不知道，同一個 repo 不能再混用 herdr 或手動 `git worktree`。
- **Windows 和 WSL 各一套 skills、agents、hooks。** 站在 Windows 專案看到的是 Windows 那套。
- **寫 code 和編排分在兩個 app。** VS Code 和 Orca 都要開。
