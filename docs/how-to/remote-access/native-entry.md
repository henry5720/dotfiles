# Windows 的原生入口：windows-mcp-hosts

Windows 主機勾了 `agent-config` 後，`windows-mcp-hosts` 是一支原生 `.exe`；這份處理它的啟用、「client 找不到 command」和更新失敗。
它不授權 agent 操作桌面，也不會替你開 Windows-MCP。Linux、macOS 是 `~/.local/bin` 的 symlink，指向 agent-config，不用看這份。

## 啟用

1. 照平常的流程 `chezmoi apply`。勾了 `agent-config` 才生成入口。
2. 跑 `windows-mcp-hosts --help`。這一步不讀服務配置、不啟 backend。
3. 要讓 client 操作**這台自己**的桌面，由配置擁有人在私人服務配置加 `proxy.local_stdio_windows`。安裝器不會代填；配置來源見[部署私人配置](configuration.md)。
4. 跑 `windows-mcp-hosts config check`，有效後再讓 client 載入 MCP。client 一律經 `windows-mcp-hosts mcp windows-mcp`，不直接接 backend exe。
5. 在 client 看到工具列表就完成。呼叫工具時要明選 `local=true` 或 `host`，不能兩個一起；規則在 [windows-sop skill](https://github.com/henry5720/agent-config/blob/main/skills/windows-sop/SKILL.md)。

## Windows 找不到 command

`windows-mcp-hosts.exe`、同名 `.json` 與 `device-entry-owned.json` 裝在 `%LOCALAPPDATA%\Programs\skillshare`。這是 [Skillshare 官方 installer 已註冊 PATH 的位置](https://github.com/runkids/skillshare/blob/v0.38.6/install.ps1#L64-L79)，不是 PowerShell profile 才加進 PATH 的 `.local\bin`。

先查：

```powershell
where.exe windows-mcp-hosts
windows-mcp-hosts --help
```

- 目錄沒註冊 PATH、Skillshare／UV／source／entry／requirements 缺了：生成器會清楚報錯，不改全域 PATH，也不裝另一套 SDK。先補原本安裝步驟的前提。
- PATH 已註冊，但開著的 OpenCode 或終端機還找不到：舊 process 仍可能拿著舊 PATH。儲存工作後自行重開 client；生成器不會替你重啟。
- `where.exe` 只證明找得到檔案，`--help` 只證明 CLI 可啟動，都不能當 MCP 已初始化的證據。OpenCode 2.5.1 的 registry 非同步啟用；剛查一次的 `No MCP servers configured` 不足以判定 exporter 格式有錯，仍要等載入完成及工具列表。
- TEMP/TMP 的 Unicode 路徑：生成器現以同 runtime 既有 `csc.exe`、原值 Unicode child 環境及 UTF-8 BOM source／response file 編譯，不用 ASCII fallback，也不改全域 TEMP/TMP。Windows x64、WinPS 5.1／Framework compiler 4.8.9221.0 的[正式 A 驗證](https://github.com/henry5720/dotfiles/actions/runs/49952108625)與[B 驗證](https://github.com/henry5720/dotfiles/actions/runs/49952138247)各五格皆通過，包含 Unicode 有／無空白與等長 ASCII；原 Unicode TEMP 下的正式 installer、錯誤／timeout 保留舊版本與 fake MCP 全鏈也通過。舊 `Add-Type` 調用的[歷史矩陣 3 PASS／2 FAIL](https://github.com/henry5720/dotfiles/issues/481#issuecomment-7785350520)保留作舊實作證據，不代表目前 helper 仍有相同限制，也未唯一確證當時失敗的根因。Windows ARM64、其他 compiler build、企業安全政策及真 backend／桌面操作尚未驗證；這兩次 CI 不替代目標主機的受控驗收。
- 出現 compiler／執行政策錯誤：需要既有 Windows PowerShell 5.1、.NET Framework compiler 與允許編譯／執行的政策。不自裝 SDK、不加 Defender 排除、不繞過 AppLocker。未簽署生成 exe 是否允許，留在那台主機的受控驗收確認。

## 以前裝過 device-access、remote-access

這兩個入口已移除（[agent-config #210](https://github.com/henry5720/agent-config/issues/210)），下次 `chezmoi apply` 會自動清：

- **勾了 `agent-config` 的 Windows**：生成器把 `device-entry-owned.json` 記著的舊 `.exe`、`.json` 移進 `device-entry-recovery-*`，清單只留 `windows-mcp-hosts`；中途失敗會整組還原。
- **Linux、macOS**：`.chezmoiremove` 刪掉 `~/.local/bin` 的兩個 symlink。
- **沒勾 `agent-config` 的 Windows**：生成器不跑，要自己刪。確定不再用原生入口時，在 PowerShell 跑：

  ```powershell
  Remove-Item "$env:LOCALAPPDATA\Programs\skillshare\*" -Include device-access.exe,device-access.json,remote-access.exe,remote-access.json,windows-mcp-hosts.exe,windows-mcp-hosts.json,device-entry-owned.json
  ```

  `device-entry-owned.json` 要一起刪：只刪 exe 的話，之後再勾 `agent-config`，生成器會因為清單對不上而停下。

## 更新失敗或留下 journal

正常重跑而內容沒變，不會重新編譯或改寫入口。新版本先在 TEMP 編譯並驗 `--help`，不預熱 backend；owner/hash 只用來判斷哪些檔案由生成器管理，**不是簽章或抗惡意竄改保證**。

如果看到 `native entry: update pending`（exit 75）：

1. 不要手動刪 `device-entry-update.json`，也不要自己換 exe。
2. 在下一次已安排的 dotfiles 更新重跑生成器。它會在 exclusive lock 下檢查 journal：manifest 尚未 commit 就恢復上一組；manifest 與全部新檔 hash 都吻合才完成新版本。journal 清除前，入口的新啟動都停止，既有已啟動的 process 不會被殺。
3. 如果回報 unknown content／backup 缺失，先停下來交給維護者，不覆寫陌生 exe、JSON 或 manifest。保留 `device-entry-recovery-*` 與錯誤訊息供恢復；這些是安裝產物，不進 git。

跨多個檔案無法做到單一檔案系統 atomic commit；這裡用 journal gate 避免新啟動吃到半套資料。manifest 是 commit point，commit 前失敗回復舊組，commit 後中斷則驗完整新組再解除 gate。未完成恢復時不宣稱入口可用。

自訂 source 位置只接受安裝端明確傳入的絕對 `SourceRoot`，並驗 `skills/windows-sop/scripts/` 的 `windows-mcp-hosts` 與 `requirements-mcp.txt`。後續沿用 owned manifest 的已知 Root；不掃 cwd、不猜 Unix `.config`，也不新增 per-machine MCP override 或另一個全域設定欄位。需要換 Root 時由維護者重新生成，不直接編輯同名 JSON。

launcher 結束時會收掉它起的所有後代程序，所以要留在背景的程式不能經它起；`windows-mcp-hosts` 現有的子指令都沒有這種需要（`tailscale serve` 和 task 都開在遠端那台），唯一例外是 ssh-forward 模式要留在背景的 ssh，原生 Windows 控制端沒有實測過。

正常收尾若仍有 owned helper，launcher 會封住新後代並清理既有後代。等待上限是**每輪 `Complete()` 共用 5000ms**，不是每個 PID 各等 5 秒；`Main` 的錯誤處理可能再呼叫一輪，因此故障路徑最多兩輪等待預算約 10 秒，不是整個 launcher 一律 5 秒。若第二輪也失敗，可能以 .NET 未處理例外退出，不能保證都是 exit 127。fixture 在 finally 收回測試 process 的證據，不能倒推 production 自行收淨。

取消選裝工具不會自動刪未知檔案或停止正在使用的 process。
