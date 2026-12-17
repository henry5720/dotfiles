# 啟用控制端的 device-access 入口

這份處理「client 找不到入口」到「確認 gateway 已接上」；不授權 agent 操作桌面，也不會替你開 Windows-MCP 或 CUA。

## 先更新 consumer，再啟用本機 backend

1. agent-config source 必須有 `remote-access`、`device-access` 與共用的 `requirements-mcp.txt`。舊 `remote-access` 保留，不必為了換名稱刪掉舊設定。
2. 在你原本的更新流程套用 dotfiles。選了 `agent-config` 才生成入口；不要拿日常控制端替測試分支驗收。
3. 先驗 `device-access --help`。這一步不讀服務配置、不啟 backend。
4. 由配置擁有人決定是否在私人服務配置加入 optional `proxy.local_stdio_windows`。安裝器不會代填、解密或改寫它；配置來源見[部署私人配置](configuration.md)。
5. 只有在已授權讀取該配置的控制端，才執行 `device-access config check --file <配置的絕對路徑>`。確認有效後，再讓 client 載入 MCP；不要讓 client 繞過 gateway 直接接 backend exe。
6. 在 client 確認初始化與工具列表完成，再安排受控的本機／遠端操作驗收。`device-access` 的 tool 呼叫需要明選 `local=true` 或 `host`，不能兩個一起，也不按 hostname 猜是不是同一台。

安裝及 tool 選擇規則由 [agent-config 的 device-access skill](https://github.com/henry5720/agent-config/blob/a731a080e06da3415c2011415e6d5fea7e1df14f/skills/device-access/SKILL.md) 定義；dotfiles 不複製 gateway 邏輯或依賴 pins。

## Windows 找不到 command

Windows 的兩個 `.exe`、同名 `.json` 與 `device-entry-owned.json` 裝在 `%LOCALAPPDATA%\Programs\skillshare`。這是 [Skillshare 官方 installer 已註冊 PATH 的位置](https://github.com/runkids/skillshare/blob/v0.38.6/install.ps1#L64-L79)，不是 PowerShell profile 才加進 PATH 的 `.local\bin`。

先查：

```powershell
where.exe device-access
where.exe remote-access
device-access --help
```

- 目錄沒註冊 PATH、Skillshare／UV／source／entry／requirements 缺了：生成器會清楚報錯，不改全域 PATH，也不裝另一套 SDK。先補原本安裝步驟的前提。
- PATH 已註冊，但開著的 OpenCode 或終端機還找不到：舊 process 仍可能拿著舊 PATH。儲存工作後自行重開 client；生成器不會替你重啟。
- `where.exe` 只證明找得到檔案，`--help` 只證明 CLI 可啟動，都不能當 MCP 已初始化的證據。OpenCode 2.5.1 的 registry 非同步啟用；剛查一次的 `No MCP servers configured` 不足以判定 exporter 格式有錯，仍要等載入完成及工具列表。
- TEMP/TMP 的 Unicode 路徑：生成器現以同 runtime 既有 `csc.exe`、原值 Unicode child 環境及 UTF-8 BOM source／response file 編譯，不用 ASCII fallback，也不改全域 TEMP/TMP。Windows x64、WinPS 5.1／Framework compiler 4.8.9221.0 的[正式 A 驗證](https://github.com/henry5720/dotfiles/actions/runs/49952108625)與[B 驗證](https://github.com/henry5720/dotfiles/actions/runs/49952138247)各五格皆通過，包含 Unicode 有／無空白與等長 ASCII；原 Unicode TEMP 下的正式 installer、錯誤／timeout 保留舊版本與 fake MCP 全鏈也通過。舊 `Add-Type` 調用的[歷史矩陣 3 PASS／2 FAIL](https://github.com/henry5720/dotfiles/issues/481#issuecomment-7785350520)保留作舊實作證據，不代表目前 helper 仍有相同限制，也未唯一確證當時失敗的根因。Windows ARM64、其他 compiler build、企業安全政策及真 backend／桌面操作尚未驗證；這兩次 CI 不替代目標主機的受控驗收。
- 出現 compiler／執行政策錯誤：需要既有 Windows PowerShell 5.1、.NET Framework compiler 與允許編譯／執行的政策。不自裝 SDK、不加 Defender 排除、不繞過 AppLocker。未簽署生成 exe 是否允許，留在那台主機的受控驗收確認。

Linux、macOS、Termux 的兩個名稱仍是 `.local/bin` symlink，指向 agent-config source；Windows 不部署這兩個 POSIX symlink。

## 更新失敗或留下 journal

正常重跑而內容沒變，不會重新編譯或改寫入口。新版本先在 TEMP 編譯並驗 `--help`，不預熱 backend；owner/hash 只用來判斷哪些檔案由生成器管理，**不是簽章或抗惡意竄改保證**。

如果看到 `native entry: update pending`（exit 75）：

1. 不要手動刪 `device-entry-update.json`，也不要只換其中一個 alias。
2. 在下一次已安排的 dotfiles 更新重跑生成器。它會在 exclusive lock 下檢查 journal：manifest 尚未 commit 就恢復上一組；manifest 與全部新檔 hash 都吻合才完成新版本。journal 清除前，兩個 alias 的新啟動都停止，既有已啟動的 process 不會被殺。
3. 如果回報 unknown content／backup 缺失，先停下來交給維護者，不覆寫陌生 exe、JSON 或 manifest。保留 `device-entry-recovery-*` 與錯誤訊息供恢復；這些是安裝產物，不進 git。

跨多個檔案無法做到單一檔案系統 atomic commit；這裡用 journal gate 避免新啟動吃到半套資料。manifest 是 commit point，commit 前失敗回復舊組，commit 後中斷則驗完整新組再解除 gate。未完成恢復時不宣稱舊／新入口可用。

自訂 source 位置只接受安裝端明確傳入的絕對 `SourceRoot`，並驗 `skills/<entry>/scripts/<entry>` 與共用 requirements。後續沿用 owned manifest 的已知 Root；不掃 cwd、不猜 Unix `.config`，也不新增 per-machine MCP override 或另一個全域設定欄位。需要換 Root 時由維護者重新生成，不直接編輯同名 JSON。

正常收尾若仍有 owned helper，launcher 會封住新後代並清理既有後代。等待上限是**每輪 `Complete()` 共用 5000ms**，不是每個 PID 各等 5 秒；`Main` 的錯誤處理可能再呼叫一輪，因此故障路徑最多兩輪等待預算約 10 秒，不是整個 launcher 一律 5 秒。若第二輪也失敗，可能以 .NET 未處理例外退出，不能保證都是 exit 127。fixture 在 finally 收回測試 process 的證據，不能倒推 production 自行收淨。

取消選裝工具不會自動刪未知檔案或停止正在使用的 process。
