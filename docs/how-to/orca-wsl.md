# Orca 接 WSL 的 repo

在 Windows 裝 Orca，讓它開的 terminal 和 agent 跑在 WSL、worktree 建在 WSL 的檔案系統。
步驟是 2026-07-28 在 Orca 1.4.159、Windows 11 + WSL2 Ubuntu 24.04 上走過的。Orca 本身怎麼用見[工具文件](../tools/orca.md)。

```text
WSL 前置 → .wslconfig → Orca 設定兩個值 → 註冊 repo → 驗證
```

要設的只有兩個 Orca 設定值和每個 repo 註冊一次；自動切 `wsl.exe`、`cd` 到專案、補 `PATH` 是 Orca 原始碼寫死的。
不要把舊機器的 `orca-data.json` 複製過來：裡面有那台的 runtimeId、authToken、repo id 和絕對路徑。

下面的代稱：

| 代稱 | 怎麼查 |
|---|---|
| `<DISTRO>` | `wsl.exe -l -v` |
| `<WSL_USER>` | `wsl.exe -d <DISTRO> -e bash -c 'id -un'` |
| `<WIN_USER>` | PowerShell 的 `$env:USERNAME` |

## WSL 前置

WSL 照[新機器設定](../new-machine-setup.md)裝完，勾 claude（要 Codex 就勾 codex）、node，登入一次。
接著在 PowerShell 確認 Orca 會用到的指令都在 WSL 裡：

```powershell
wsl.exe -d <DISTRO> -e zsh -ilc 'for c in node npm git claude; do printf "%s=%s\n" "$c" "$(command -v $c || echo MISSING)"; done'
```

一律用 `zsh -ilc` 驗：Orca 開的是互動式 login shell，用 `bash -lc` 會載入不同的 rc 檔，結論相反。

完成條件：四個都有路徑，而且沒有一個是 `/mnt/` 開頭。`/mnt/` 開頭代表 Windows 的程式從 PATH 漏進來，
在 `.zshrc` 讓 WSL 的路徑排前面，或在 `/etc/wsl.conf` 設 `[interop] appendWindowsPath=false`（`code.exe` 這類互通也會一起沒有）。

再確認 rc 檔沒有印東西：

```powershell
wsl.exe -d <DISTRO> -e zsh -ilc 'git --version'
```

完成條件：只有 git 版本一行。多印了東西（例如 `fastfetch` 的系統資訊），Orca 會偵測不到 repo 的 GitHub 來源，
處理見工具文件的[坑](../tools/orca.md#orca-偵測不到-repo-的-github-來源)。

## .wslconfig

勾了 Windows 段的 chezmoi 會部署 `%USERPROFILE%\.wslconfig`，裡面已經是 `networkingMode=mirrored`，見 [Windows 主機〈WSL 網路〉](windows.md#wsl-網路mirrored-與-nat-portproxy)。
mirrored 讓 Orca 的內建瀏覽器打 `http://localhost:<port>` 直接到 WSL 的 dev server，不用轉 port。

## Orca 設定兩個值

Settings 裡把 agent runtime 設成 WSL。寫進 `%APPDATA%\orca\profiles\local-default\orca-data.json` 的值應該是：

```jsonc
{
  "localAccountRuntime": "wsl",                                          // 原本是 "host"
  "localWindowsRuntimeDefault": { "kind": "wsl", "distro": "<DISTRO>" }, // 原本是 {"kind":"windows-host"}
  "terminalWindowsWslDistro": "<DISTRO>",                                // 通常自動偵測好了
  "terminalWindowsShell": "powershell.exe"                               // 不要改
}
```

用 GUI 改。要直接改檔得先關 Orca，否則 Orca 記憶體裡的設定會蓋回去；
agent 自己跑在 Orca 的 terminal 裡時，關 Orca 會把它一起關掉。在 PowerShell 查自己是不是 Orca 開的：

```powershell
$p = Get-CimInstance Win32_Process -Filter "ProcessId=$PID"
while ($p.ParentProcessId) { $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)"; $p.Name }
```

列出 `Orca.exe` 就用 GUI 或 CLI 改。

## 註冊 repo

每個 repo 一次，在 PowerShell：

```powershell
orca repo add --path "\\wsl.localhost\<DISTRO>\home\<WSL_USER>\code\<REPO>" --json
```

GUI 的話：Add Project → **local folder**（不是 SSH）→ 路徑欄貼上面的 UNC。Orca 沒有 WSL 專用的入口（#8286），
Windows 把 `\\wsl.localhost\…` 當本機路徑，所以走 local folder。CLI 跟 GUI 走同一段程式但不經過選檔視窗，比較穩。

不要用 `D:\…` 或 SSH 註冊，原因見 [ADR 0008](../adr/0008-orca-on-windows-repos-in-wsl.md)。

## 驗證

### terminal 開在 WSL

```powershell
$r = orca terminal create --worktree "path:\\wsl.localhost\<DISTRO>\home\<WSL_USER>\code\<REPO>" --json | ConvertFrom-Json
$r.result.terminal.hostPlatform      # 要是 linux
$h = $r.result.terminal.handle
orca terminal send --terminal $h --text 'echo SHELL=$0; pwd; command -v node claude; uname -r' --enter
Start-Sleep 3
orca terminal read --terminal $h --limit 20
```

完成條件：shell 是 zsh、`pwd` 是 `/home/<WSL_USER>/code/<REPO>`、`node` 和 `claude` 是 WSL 的路徑、kernel 是 `…-microsoft-standard-WSL2`。
`pwd` 出現 `/mnt/c` 或 `/mnt/d` 代表 repo 不是用 UNC 註冊，回上一步重新註冊。

### agent hook

在剛才的 terminal 開 `claude`，再查它的環境變數：

```powershell
wsl.exe -d <DISTRO> -e bash -c 'pgrep -x claude | tail -1'
wsl.exe -d <DISTRO> -e bash -c 'tr "\0" "\n" < /proc/<PID>/environ | grep ^ORCA'
wsl.exe -d <DISTRO> -e bash -c 'ls ~/.orca/agent-hooks/claude-hook.sh && grep -c "\"hooks\"" ~/.claude/settings.json'
```

完成條件：有 `ORCA_TERMINAL_HANDLE`、`ORCA_WORKTREE_ID`、`ORCA_AGENT_HOOK_TOKEN`、`ORCA_AGENT_HOOK_PORT` 四個，hook 腳本存在。
缺的話是 #7563：terminal 裡的 `claude` 能用，但 Orca 的 agent 選單接不到它。

### 其他

| 項目 | 怎麼驗 | 完成條件 |
|---|---|---|
| GitHub 來源 | 看 `orca repo add` 的回傳 | `gitRemoteIdentity.remoteUrl` 有值 |
| 瀏覽器 | WSL 起 dev server，Orca 內建瀏覽器開 `http://localhost:<port>` | 頁面打得開 |
| computer use | `orca computer capabilities` | 有 `orca-computer-use-windows (win32, protocol 1)` |

## 加 Codex

在 WSL 裝（勾 codex 或 `npm i -g @openai/codex`），跑一次 `codex` 登入，再到 Orca 的帳號切換 → **Add a WSL-hosted Codex account**。
Orca 會在 `~/.local/share/orca/codex-accounts/<id>/home` 開一個隔開的帳號家目錄；各 agent 的 hook 腳本已經在 `~/.orca/agent-hooks/`。

不要裝在 Windows：runtime 是 WSL，Windows 的 CLI 不會被用到。WSL 上 Codex 的已知問題見工具文件的[其他已知問題](../tools/orca.md#其他已知問題)。
