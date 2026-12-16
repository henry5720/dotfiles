# Cua Driver

## 為什麼裝

Windows 選裝的桌面操作 Driver，供 agent-config 的 [remote-access skill](https://github.com/henry5720/agent-config/blob/main/skills/remote-access/SKILL.md) 使用。dotfiles **只裝程式**，不連桌面、不改 PATH 或 agent MCP、不建立或重設自啟 task、不啟停 daemon，也不重啟 Herdr。服務與連線操作看該 skill，不在這裡複製。

這是 **dotfiles 管理官方 release ZIP 的解壓方式，不是官方文件化的 manual install**。2026-12-16 檢查官方 installer：`-NoAutoStart` 仍會更新既有 task，且無條件執行 daemon repair，不能滿足「只安裝」的要求，因此不用 installer，也不裁切它。

| 勾選後的狀況 | dotfiles 做什麼 |
|---|---|
| 官方預設位置的 `cua-driver.exe --version` 可執行 | 保留，不更新官方那份 |
| 官方 junction 在此 session 無法讀取 | 記入裝失敗與重試，不把它當缺檔重新安裝；由有桌面權限的人確認 |
| 官方 exe 不存在（只有目錄不算） | 下載工具表固定版的完整 ZIP；比 SHA256，再驗三支 exe 的 Authenticode 為 `Valid` 且 signer 為 `Cua AI, Inc.`，最後執行 `--version` 驗版本 |
| 自有固定版已完整、簽章與版本驗證成功 | 不重下載；確認選用指標 |
| 下載、checksum、解壓、簽章或版本驗證失敗 | 不切換版本，舊版與指標保留；apply 最後列出，下次 apply 重試 |
| 未勾選或非 Windows | 不執行安裝；取消勾選不移除已裝程式 |

## 路徑與更新

根目錄是 `%LOCALAPPDATA%\Programs\Cua\dotfiles-driver`，不與官方 `%LOCALAPPDATA%\Programs\Cua\cua-driver\bin` 共用。

```text
%LOCALAPPDATA%\Programs\Cua\dotfiles-driver\
├── current.json                 {"version":"0.73.7","arch":"x86_64"}（ARM64 為 arm64）
└── releases\
    ├── 0.73.7-windows-x86_64\cua-driver.exe
    └── 0.73.7-windows-arm64\cua-driver.exe
```

每台只下載符合架構的那份，完整保留 DLL、helper、license 等檔案。先在同一磁碟的暫存目錄驗證，再新增版本目錄，最後原子替換 `current.json`；不建立 junction，也不刪除舊版本。已有同名但損壞的自有版本目錄時報錯，不默默覆寫。

升版與回退都用 PR 改 `home/.chezmoidata/tool-table.yaml` 的 `cua-driver.release`（版本、兩架構 URL 與 SHA256），並同步 artifact CI 的 pin、先驗新版本的兩架構簽章。apply 驗證成功才改指標；回退是把 pin 改回仍受信任的舊版。不執行 `cua-driver update --apply`：它會呼叫有上述副作用的官方 installer。執行中的舊 daemon 不會被這個腳本更新或重啟。

## 坑

- **解壓完成不代表 remote-access 已能使用。** locator 必須先確認官方 exe；否則讀上述 `current.json`，限定 version 是三段數字、arch 是 `x86_64` 或 `arm64` 且符合本機，再組出 `releases\<version>-windows-<arch>\cua-driver.exe`，確認能執行，不掃目錄猜最新版、不接受 JSON 提供任意 executable 路徑。agent-config 的配對 locator 整合另行交付；完成與測過前，[issue #466](https://github.com/henry5720/dotfiles/issues/466) 保留 open，不能宣稱現有 remote-access 已直接支援此位置。
- **SSH 下 `Test-Path` 回 False 不代表缺檔。** 官方 bin 是 junction，elevated SSH 可能遇到未受信任掛接點；腳本先查這種錯誤，記錄後停止，不重跑 installer。此情況未在日常 desktop 重現或安裝；fixture 測試模擬它（2026-12-16）。

## 更多

- [官方 Quickstart](https://cua.ai/docs/cua-driver/quickstart)
- [官方 release 0.73.7](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.73.7)
- [官方日常操作與更新](https://cua.ai/docs/cua-driver/guides/operate)
- [兩架構六支 exe 實際驗簽 CI](https://github.com/henry5720/dotfiles/actions/runs/49699107316)：PowerShell 5.1，六支均 `Valid`、signer `Cua AI, Inc.`；不安裝或執行 Driver。
