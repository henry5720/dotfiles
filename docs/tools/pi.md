# Pi

## 為什麼裝

另一個 coding agent 選擇。Pi 管對話與 tools，模型請求經公司的 codex-lb gateway；不是在 Pi 裡執行 Codex CLI。
provider extension 與套件清單由 dotfiles／chezmoi 部署；skills、共用規則與 MCP 由 Skillshare 管。

## 常用指令

| 指令 | 這份配置的行為 |
|---|---|
| `pi --list-models codex-lb` | 從 gateway 取得目前可選的 model，以及它提供的 context 與能力資料 |
| `/codex-models` | session 裡重新整理 gateway model 清單，不保存離線快照 |
| `/reload` | 套用 dotfiles 後，重新載入 provider extension；也會重新取得 model 清單 |

`chezmoi apply` 會保留 Pi 既有的預設值。在 `/model` 或 `/thinking` 按 `Ctrl+S`，就能為新 session 儲存預設模型或思考強度。可選的 thinking level 只採 gateway 明列、Pi 認得的值。
API key 沿用 chezmoi 的 `codexLbApiKey`，不複製到 Pi 設定檔；啟動 Pi 的環境必須找得到 `chezmoi`。

## 坑

- **啟動沒有 codex-lb models**：這份配置不保存離線清單。gateway 清單 API、網路或 credential 讀取失敗時，會顯示 extension error；修好後 `/reload`。session 中手動更新失敗會明確告知，本次已載入的記憶體清單不會假裝更新成功。（2026-12-14）
- **max-out 顯示 16.4K、費用顯示 0**：gateway 沒有公布 output limit 時，extension 使用 16,384 tokens 的 client 輸出預算，不是宣稱模型只有這個上限。gateway 沒有提供價格，Pi 卻要求數值，所以價格暫填 0；不能拿它當實際帳單。（2026-12-14）

## 更多

- [Pi](https://pi.dev)
- [官方 custom provider 文件](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/custom-provider.md)
- [chezmoi execute-template](https://www.chezmoi.io/reference/commands/execute-template/)
