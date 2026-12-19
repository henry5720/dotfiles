# mise

## 為什麼裝

Linux 上 eza、fzf 這類 CLI 工具由 [mise](https://mise.jdx.dev/) 裝到家目錄，有沒有 root 都一樣。
Termux 走 `pkg`、macOS 走 `brew`，不用這份。

### 哪些工具是 mise 裝的

```text
有勾才裝，誰走 mise 看 home/.chezmoidata/tool-table.yaml
├─ 每台 Linux：eza、fzf、bat、ripgrep、starship、btop、bottom、fastfetch、ttyd（單一執行檔）
└─ 只有 apt 用不了時（沒有 root、非 Debian 系）：vim、ffmpeg、poppler、gh、code-server
   有 root 時這幾個走 apt 或官方 .deb
```

沒有 root 時還自動處理什麼，見[沒有 root 的機器](../how-to/no-root-machine.md)。

為什麼這樣分見 #231（決定）、#233（實作）。

- 清單：`~/.config/mise/conf.d/dotfiles.toml`，chezmoi 照勾選產生，別直接改
- 執行檔：`~/.local/share/mise/shims`，zsh 把它排在系統目錄前面（apt 可能有同名的舊版）
- mise 本體：`~/.local/bin/mise`

## 常用指令

| 想做什麼 | 指令 |
|---|---|
| 看裝了什麼、從哪份設定來 | `mise ls` |
| 看哪些有新版 | `mise outdated` |
| 全部更新 | `mise up`（清單寫 `latest`，會升到最新版） |
| 更新完清掉舊版 | `mise prune` |
| 某個指令實際跑哪一支 | `mise which fzf` |
| 自己另外裝一個工具 | `mise use -g <工具>`（寫進 `~/.config/mise/config.toml`，不跟 chezmoi 那份打架） |
| 移除 | 先打 `tools` 取消勾選，再 `mise uninstall <工具>`；只 uninstall 的話，清單有變時 apply 會再裝回來 |
| 更新 mise 本身 | `mise self-update` |
| 有問題先跑 | `mise doctor` |
| 列出個人全域任務（給 Agent 用 JSON） | `mise -C $HOME tasks ls --global --json` |
| 跑個人全域任務，例如看 apply 會改到哪些檔 | `mise -C $HOME run chezmoi:status` |

全域任務寫在 `~/.config/mise/conf.d/tasks.toml`（chezmoi 部署，加任務改 repo 的 `home/dot_config/mise/conf.d/tasks.toml`，寫法見那份檔頭註解）。

## 共用任務

工具不必由 mise 安裝。先在任務實際使用的帳號和 shell 確認能找到官方程式、權限足夠；SSH 能登入不代表有桌面。

- 個人跨專案流程放全域設定的 `[tasks]` 或全域任務目錄；只屬於某個專案的流程放在專案裡。
- 用 `mise tasks ls --global` 查已定義的任務，給程式讀可加 `--json`。清單不是運行狀態；查狀態要問工具本身。
- 用 `mise run --global <任務名>` 避免選到專案的同名任務。先確認目標和權限，不把私有主機或憑證寫進共用設定。
- 啟動後要留著的服務交給工具本身管理。臨時流程才安排收尾，只停這次建立且能確認身分的資源；
  無法確認就停下回報。測正常結束、失敗和取消，不假設斷線或強制終止也會執行收尾。

設定範例見 [mise Tasks](https://mise.jdx.dev/tasks/)，選擇範圍見 [mise run](https://mise.jdx.dev/cli/run.html)。

## 坑

| 狀況 | 怎麼辦 |
|---|---|
| apply 印「mise install 有工具沒裝好」 | 多半是 GitHub API 限流（未登入每小時 60 次）：`GITHUB_TOKEN=$(gh auth token) mise install` |
| 打指令跑到 apt 的舊版 | 開新的 zsh（舊 shell 的 PATH 沒有 shims 在前面）；再不行 `mise which <指令>` 看 |
| 在專案目錄 `mise run <任務>` 跑到專案的同名任務 | 專案任務蓋掉全域的；`mise run --global <任務>` 會報 `'--global' cannot be used with '[TASK]'`（`--global` 只篩選單）。改用 `mise -C $HOME run <任務>`，全域任務本來就在家目錄跑（2026-12 實測 mise 2026.11.15） |
| bash 裡找不到 eza 這類指令 | 只有 zsh 把 shims 加進 PATH；bash 用 `~/.local/share/mise/shims/<指令>` |

## 更多

其他指令、設定檔格式見[官方文件](https://mise.jdx.dev/)（[CLI 參考](https://mise.jdx.dev/cli/)）。
