# 部署遠端工具的私人配置

讓 EC2 等控制端的 agent 按需啟動、接入遠端工具，不用每次先到受控機器手動開服務。這次只分開配置來源，沒有新增 Linux／macOS 的啟動 backend，也沒有改 CUA 的桌面 session 呼叫方式。

## 哪份檔案由誰管

| 內容 | 唯一來源 | 部署結果 |
|---|---|---|
| skill、CLI、adapter、配置格式與公開範例 | agent-config 的 remote-access | Skillshare 連到各 target |
| 實際服務定義、Host 覆寫、allowlist | 本 repo 的 `home/.remote-access-services.age` | `~/.config/remote-access/services.yaml` |
| SSH Host | 本 repo 的 `home/.ssh-hosts.age` | SSH config，見 [sshd](sshd.md) |
| API key／token | 各工具既有秘密機制 | 不從服務 YAML 搬入秘密值 |
| port、PID、已連線紀錄 | 控制端當次產生 | 留在本機，不同步到其他機器 |

chezmoi 的 target 固定在 `~/.config/remote-access/services.yaml`，不隨 `XDG_CONFIG_HOME` 搬動。若控制端另設 XDG 路徑，需明確設定 `REMOTE_ACCESS_SERVICES` 指向這份部署檔案的絕對路徑（MCP 啟動環境也要有），或自行部署至 XDG 目錄；不會默默 fallback。

CLI 只讀一份實際配置；公開 example 不參與合併，也不會在缺檔時自動啟用。環境變數／選檔、離線驗證與格式範例，以 [remote-access skill](https://github.com/henry5720/agent-config/blob/main/skills/remote-access/SKILL.md#控制端配置) 和工具 `--help` 為準。

## 部署到受信任的控制端

1. 選裝 `agent-config`，並在可信任的控制端配置既有的 age identity，見 [SSH 配置的加密方式](sshd.md)。不把解密金鑰或整份私人清單發給每台受控機器。
2. 更新 dotfiles 與 agent-config 後，對私人服務配置的 target 執行 chezmoi diff／apply；只部署配置，不執行遠端啟停。
3. 按 remote-access skill 做離線驗證，再按服務自己的規則確認安裝、登入 session、權限與接入。格式通過不代表遠端服務已可用。

只有「選了 agent-config、identity 檔存在、密文存在」才管理這個 target。沒有 key 的機器照常安裝其他工具，這份配置略過；既有 target 不被空檔覆蓋。有 key 但解密失敗則報錯，不默默改用 example。

Linux／macOS 部署檔案權限為 600、目錄 700。Windows 的機密性還需要正確的檔案系統 ACL；Linux 上模擬 Windows 路徑的測試不代表已驗證原生 Windows ACL。

## 修改與更新

- 修改實際配置：在有 identity 的可信任機器，用 chezmoi 的 [edit-encrypted](https://www.chezmoi.io/reference/commands/edit-encrypted/) 編輯 `home/.remote-access-services.age`，與 [SSH 加密檔](sshd.md) 同一種流程。只 commit 密文，不 commit 解密暫存檔。
- fork 使用者：刪除原作者密文，使用自己的 key 與配置；公開範例在 [services.example.yaml](https://github.com/henry5720/agent-config/blob/main/skills/remote-access/services.example.yaml)。不要因為下載 repo 就取得或要求原作者的解密金鑰。
- example 更新不覆蓋實際配置。新增服務需自行加入；配置格式不相容時先依驗證訊息遷移，不在每次啟動時自動重寫。
- 本輪只把 `mode: serve` 改成 `mode: tailscale-serve`、`mode: forward` 改成 `mode: ssh-forward`；服務本身與 `hosts` 覆寫都要改，`herdr` 不變。先準備相配的新 CLI 與新密文，再成對切換；不要單獨部署新配置給舊 CLI，或讓新 CLI 讀舊配置。key、port、allowlist 和 task 不隨改名而變更。
- 秘密值留在原機制；例如 `key.env` 是既有秘密檔裡的名稱，不是把 key 放到 YAML 的位置。這次遷移不輪替任何 key。

配置的 template 在 `home/dot_config/private_remote-access/private_services.yaml.tmpl`，部署條件在 `home/.chezmoiignore`。條件與加密部署使用 chezmoi 現有能力：[機器差異](https://www.chezmoi.io/user-guide/manage-machine-to-machine-differences/)、[age](https://www.chezmoi.io/user-guide/encryption/age/)。
