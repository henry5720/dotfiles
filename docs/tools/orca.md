# Orca

## 為什麼裝

Orca 管 worktree、開 agent、看 diff、用內建瀏覽器預覽網頁，取代 herdr 加一堆 terminal 的編排工作。
寫 code 還是用 VS Code：Orca 的編輯器是 Monaco，有語法高亮、搜尋、diff，但沒有 language server，
TS 型別錯誤、跳定義、ESLint、debugger 都沒有。

Orca 不由這個 repo 裝：Windows 上手動裝[官方安裝檔](https://www.onorca.dev/docs/install)，repo 和執行都留在 WSL。
接起來的步驟見 [Orca 接 WSL 的 repo](../how-to/orca-wsl.md)，為什麼這樣分見 [ADR 0008](../adr/0008-orca-on-windows-repos-in-wsl.md)。

```text
Windows：Orca 介面、內建瀏覽器（Windows 的 Chromium，有 GPU）、computer use
   │  檔案：9P，Windows 看到的 \\wsl.localhost\<DISTRO>\home\<WSL_USER>\code\<REPO>
   │        和 WSL 的 /home/<WSL_USER>/code/<REPO> 是同一份檔案，沒有複製
   │  網路：.wslconfig 的 networkingMode=mirrored，Windows 打 localhost 就到 WSL
WSL：git、node、agent、dev server 全部在這裡跑
```

| 做什麼 | 用哪個 |
|---|---|
| 寫 code（型別檢查、跳定義、ESLint、debugger） | VS Code + WSL Remote |
| worktree、開 agent、diff review、預覽網頁 | Orca |
| 實際執行 shell、node、git、agent | WSL |

### 看起來像設錯，其實是刻意的

| 看起來 | 為什麼不改 |
|---|---|
| Orca 設定的 `terminalWindowsShell` 是 `powershell.exe` | repo 在 WSL 時 Orca 自動開 `wsl.exe`，排在全域設定之前；改全域會讓 Windows 的專案也跑進 WSL |
| repo 註冊的路徑是 UNC（`\\wsl.localhost\…`），不是 `/home/…` | 只有 UNC 會讓 Orca 把 worktree 建在 WSL 的 ext4 |
| Windows 和 WSL 各有一套 skills、agents、hooks | Orca 照專案的 runtime 分開掃，兩邊不會混；不要試著合併 |

理由和原始碼出處見 [ADR 0008](../adr/0008-orca-on-windows-repos-in-wsl.md)。

## 常用指令

### 先選執行檔名

| 在哪 | 打什麼 |
|---|---|
| PowerShell、cmd（Windows） | `orca` |
| WSL，含 Orca 開的 terminal 和 agent | `orca-ide`（`$ORCA_CLI_COMMAND` 的值） |

WSL 裡沒有 `orca`；一般 Linux 上光打 `orca` 會開 GNOME 螢幕報讀器開始朗讀。下面都寫 `orca-ide`，在 PowerShell 換成 `orca`。

```bash
orca-ide status                    # runtime 連不連得到
orca-ide repo list
orca-ide repo add --path '\\wsl.localhost\<DISTRO>\home\<WSL_USER>\code\<REPO>' --json
orca-ide project setups            # 列出 setup id，刪專案要用
orca-ide project setup-delete --setup <setup-id>
orca-ide worktree list --repo id:<repoId>
orca-ide worktree create --name <名稱> --agent codex --prompt "<完整交代>" --json   # 建 worktree、開 agent、送 prompt 一次做完
orca-ide worktree ps               # 各 worktree 的摘要
orca-ide terminal create --worktree active --title build --command "npm run build" --json
orca-ide terminal wait --terminal <handle> --for exit --timeout-ms 600000 --json
orca-ide terminal read --terminal <handle> --limit 60 --json
orca-ide computer capabilities
orca-ide agent hooks status
```

長跑的指令用 `terminal create --command` 丟出去，比 agent 自己開背景程序好：Orca 裡看得到那個分頁。

### orca 的 skill 只是路標

`~/.claude/skills/` 裡的 orca-cli、orchestration、computer-use 只有 description 和一句「去跑 `skills get`」，
完整用法在 Orca 執行檔裡，跟著版本走：

```bash
orca-ide skills list
orca-ide skills get orca-cli
```

Orca 沒有 `skills install` 指令，只有 Settings → Skills 的畫面。三支 skill 的分工：

| 要做的事 | 用哪支 | 做完會不會回報 |
|---|---|---|
| 丟給另一個 agent、交接、另開 worktree | orca-cli | 不會，派完就走 |
| worktree、terminal、repo、automation、內建瀏覽器 | orca-cli | — |
| 派工並等結果、監督、decision gate | orchestration | 會 |
| 操作桌面 app（Chrome、通訊軟體、Orca 自己的畫面） | computer-use | — |

「開個 worktree 讓 codex 修完再跟我說」不會觸發監督，guide 只認關鍵字。要等結果就明講「監督」或「等他做完回報」。

orchestration 有三件事跟直覺相反：

| 看到 | 實際 |
|---|---|
| `orchestration check --wait` 只回一則 | 開了 N 個 worker 要等 N 次 |
| timeout 或 `count:0` | 不是失敗，coding task 常跑 15–60 分鐘，再等一次 |
| 收到 heartbeat | 只代表 worker 還活著，不代表做完，別砍它 |

派工時 `orchestration dispatch` 要加 `--inject`，對方的 prompt 才會帶「做完要回報」那段。
不要 `orchestration reset --all`：task 和訊息是整個 runtime 共用的，會清掉別的 worktree 的。

### 出問題時看的檔

```text
Windows %APPDATA%\orca\
  profiles\local-default\orca-data.json   所有設定、repo 和 worktree 註冊
  orca-runtime.json                       runtimeId、pid、authToken（Orca 關掉就消失）
  agent-hooks\last-status.json            agent 偵測結果，看 hook 有沒有在跑
  logs\daemon.log                         terminal 的生命週期
  logs\main.trace.ndjson                  完整 trace：git 指令耗時、crash 前的紀錄

WSL
  ~/.orca/agent-hooks/                    各 agent 的 hook 腳本
  ~/.local/share/orca/codex-accounts/<id>/home/   各 Codex 帳號自己的家目錄
  ~/orca/workspaces/<repo>/<名稱>/        Orca 建的 worktree
```

## 坑

以下是 2026-07-28 在 Orca 1.4.159、Windows 11 + WSL2 Ubuntu 24.04 實測。Orca 官方在 #8286 說 project 一定是 Windows 那邊的東西，
WSL 只算 shell，所以路徑轉換類的問題會一直有。

### Orca 偵測不到 repo 的 GitHub 來源

- 症狀：`orca repo add` 回傳的 `gitRemoteIdentity.remoteUrl` 是空的。
- 原因：Orca 用互動式 login shell（`zsh -ilc`）跑 git 再讀輸出，rc 檔印出的任何東西都會混進去（#10917）。
  這個 repo 的 `home/dot_zshrc` 開頭會跑 `fastfetch`，從這裡裝的機器一定會中。
- 解法：在 WSL 跑 `zsh -ilc 'git --version'`，輸出要只有版本那一行。不是的話，把 `fastfetch` 那行包在只有 terminal 才跑的判斷裡（例如 `[[ -t 1 ]]`），或在那台拿掉。
  用 `bash -lc` 驗證會得到相反結論，因為 Orca 用的是 `-ilc`。

### Orca 的 agent 選單找不到 Claude

- 症狀：terminal 裡打 `claude` 正常，GUI 的 agent 選單沒有它（#7563）。
- 原因：Orca 的 hook 沒注入到 WSL。
- 解法：照 [Orca 接 WSL 的 repo〈agent hook〉](../how-to/orca-wsl.md#agent-hook) 檢查環境變數和 hook 腳本。

### 在 Orca 外面建、刪的 worktree，Orca 看不到

- 症狀：用 `git worktree add` 或 herdr 建的 worktree 不出現；外面刪掉的 worktree 變成刪不掉的幽靈列（#10951）。
- 原因：repo 在 WSL 時 Orca 不監看 worktree 目錄，原始碼註解寫 WSL 的 UNC 路徑監看不可靠。只有 Orca 自己建的會寫進它的資料庫。
- 解法：同一個 repo 的 worktree 一律用 Orca 建、刪，不混用 herdr 或手動 `git worktree`。

### WSL 下刪 worktree 失敗

- 症狀：刪 worktree 回 `selector_not_found`（#9197）。
- 解法：手動 `git worktree remove <路徑>`，再 `orca-ide worktree rm --force`。

### skill 裝了，Orca 的 Skills 畫面看不到

- 原因：Orca 照目前所在專案的 runtime 決定掃哪邊。站在全域設定頁或 Windows 的專案，掃的是 Windows 的 `C:\Users\<WIN_USER>\.claude\skills\`，不是 WSL 的 `~/.claude/skills/`。
- 解法，照順序試：
  1. 先切到 WSL 的專案再開 Skills 畫面。
  2. 開新的 pane 或重開 Orca：Skills 清單每個 pane 快取一次，pane 開了之後才裝的不會出現。
  3. 手動跑 Orca 用的搜尋，確認 skill 在掃描範圍內，正常一秒內跑完（Orca 等 10 秒就放棄）：
     ```bash
     find -L "$HOME/.claude/skills" -mindepth 1 -maxdepth 5 -type f -name 'SKILL.md'
     ```
- 移除用不到的 Windows 專案註冊，就不會站錯邊。

### GUI 給的 skill 安裝指令卡住

- 症狀：Orca 產的安裝指令是 2KB 的 PowerShell + base64，跑了卡在互動選單。
- 原因：指令缺 `--agent` 和 `--yes`；base64 是為了讓一行指令穿過 PowerShell → `wsl.exe` → `sh` → login shell 四層。
- 解法：直接在 WSL 跑，裝到 WSL 的 `~/.claude/skills/<SKILL>`：
  ```bash
  npx skills add <repo-url> --skill <SKILL> --agent claude-code --global --yes
  ```

### 建 worktree 的分支名多了使用者名稱

- 症狀：`orca-ide worktree create --name dev --base-branch dev` 建出新分支 `<GitHub 帳號>/dev`，不是沿用 `dev`。
- 原因：Orca 設定 `branchPrefix: "git-username"`。
- 解法：要沿用既有分支時，建完進 worktree `git checkout <分支>`，再 `git branch -d <帳號>/<名稱>` 刪掉多的那個。

### git 操作每次慢一秒

- 症狀：每次 `git worktree`、`rev-parse` 約 1.0–1.1 秒（#9284、#9768），註冊的 repo 越多越慢。
- 解法：移除不用的 repo 註冊。

### 其他已知問題

| 症狀 | 對策 |
|---|---|
| Orca 重開後，留下來的 terminal 捲動紀錄清空（#9229） | 開新 terminal；程序本身還在 |
| PowerShell 的 `terminal send --text` 內含雙引號被拆碎 | 外層用單引號，裡面不用雙引號 |
| WSL 的 Codex 中文偶爾亂碼（#8475） | 留意輸出 |
| WSL 的 Codex 重開後 hook 授權不見（#8269） | 重新授權 |
| Chat 畫面看不到 Codex 回應、不能在 Chat 和 CLI 之間切（#10326、#10523） | 用 terminal，不用 Chat 畫面 |
| 接過 remote environment 之後 WSL 開關永久停用（#9630） | 不要同時掛 remote environment |
| computer use 抓不到另存新檔等系統對話框、右鍵選單、選單列，也沒有 OCR（provider `orca-computer-use-windows` protocol 1） | 走檔案對話框的流程改用別的方法；只能操作有 accessibility node 的元件 |
| computer use 的 element index 用一次就失效 | 每次點擊、捲動、換頁後重抓 `computer get-app-state` |
| Settings 說 orchestration 要在 Experimental 打開，`orca-data.json` 卻沒有對應設定 | CLI 實測可以直接用，旗標看來只擋畫面 |

### 不要做

- Orca 開著時直接改 `orca-data.json`：Orca 記憶體裡的設定會蓋回去。關掉 Orca 再改，或用 GUI。
- agent 自己跑在 Orca 的 terminal 裡時關 Orca：會把自己一起關掉。
- 把 `orca-data.json` 複製到新機器：裡面有那台的 runtimeId、authToken、repo id 和絕對路徑。
- 用 `orchestration` 做單純交接：會留下 coordinator 的 task，污染共用狀態；交接用 `orca-cli`。
- 一次開大量 worker worktree：會疊上刪除失敗（#9197）和 git 慢（#9284）。

## 更多

- [Orca 官方文件](https://www.onorca.dev/docs)：[Install](https://www.onorca.dev/docs/install)、[Terminal](https://www.onorca.dev/docs/terminal)、[Codex in Orca](https://www.onorca.dev/docs/agents/codex)
- [stablyai/orca](https://github.com/stablyai/orca)：上面的 issue 編號都在這個 repo；原始碼位置見 [ADR 0008〈原始碼出處〉](../adr/0008-orca-on-windows-repos-in-wsl.md#原始碼出處)
