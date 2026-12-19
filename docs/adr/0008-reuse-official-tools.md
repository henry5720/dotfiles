# 共用操作優先用官方工具，重複流程才做成 mise Task

人和 agent 都會用的操作，不應要求先安裝 AI client 或同步 skills。若每個工具都再包一層 CLI，
每次上游改參數、背景程序或權限行為，就要維護兩份約定。

沿用 [ADR 0005](0005-install-method-by-tool-kind.md) 的裝法。先查官方能力和現成組合，
再評估成熟替代工具。只有重複、易錯或需要配對收尾的流程才加全域 mise Task；
Task 表達不了的必要檢查才寫小腳本。選機、授權和停止服務的安全檢查不能為了縮短指令而省略。

腳本照誰維護決定放哪：skill 流程要呼叫的腳本跟著 skill 放在 agent-config，可以是完整 CLI，
理由見 agent-config 的 [ADR 0004](https://github.com/henry5720/agent-config/blob/main/docs/adr/0004-skill-scripts-placed-by-maintainer.md)；
共用任務和工作環境要用的放 dotfiles，共用任務不依賴 Skillshare。有自己的使用者、版本和測試，兩個 repo 以外也要用，
才另做獨立工具；不做 `toolctl` 這類包住所有工具的通用 CLI。

代價是沒有一個指令能列出所有服務的即時狀態，各工具仍用自己的方式查詢。
換來的是即使沒有 mise，使用者仍能走官方路徑。Skill 只補決策與操作限制，不跟著複製所有指令。

這是新增與遷移功能的判準，不是移除清單。先以 CUA 驗證；確認替代方案能在原本的使用環境運作、
盤點依賴並備妥回復方式後，才逐項宣告棄用。MCP client 能否啟動要另外驗，不能用終端機測試代替。
