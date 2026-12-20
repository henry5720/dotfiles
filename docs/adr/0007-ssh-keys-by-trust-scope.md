# ssh key 照信任範圍分，Host 段用 age 加密放進 repo

ssh 的 key 策略改過好幾次：先是「拿掉所有 IdentityFile，每台用自己的 key」，後來又改成「key 統一寫在 `Host *`」。
規則沒寫下來，每遇到新狀況就重新討論一次。改成 `Host *` 之後，連客戶主機會送出個人 key，連個人機器會送出公司 key；
連 GitHub 是哪個身分，看那台剛好有哪把 key 檔。

另外，這個 repo 是公開的，ssh config 卻寫著客戶主機的名稱、公司的 tailnet、客戶 VM 的帳號和自己的公網 IP。
authorized_keys 會從 GitHub 帳號的公鑰自動加進來，GitHub 上放過公司發的 key 和 agent 用的 key，它們就能登入每台已配置主機。

規則本身寫在 [`home/private_dot_ssh/private_config.tmpl`](../../home/private_dot_ssh/private_config.tmpl) 開頭，
改 ssh config 的人和 agent 一打開就看到。這份 ADR 記為什麼這樣定（#451）。

決定：

- key 照**信任範圍**（GLOSSARY）分：本人、公司、客戶、程式各用各的 key。一把 key 出事會波及另一群身分或機器，就分成另一把。
- 個人 key 每台產自己的，用 `gh ssh-key add` 加到 GitHub（為了 push），公鑰加進 repo 的公鑰清單，其他台下次 apply 就認得它；私鑰檔不複製。
- 每台的 authorized_keys = repo 的公鑰清單 + 那台不進 git 的 `~/.ssh/authorized_keys.local`，其他行被拿掉（#459）。只有這台有 age key 才部署，沒有 age key 的機器不管 authorized_keys（#502）：repo 是公開的，沒 fork 直接用的人不該被換成作者的公鑰清單。
- 每個 Host 群組明寫一把 key 加 `IdentitiesOnly yes`，`Host *` 不列 key。
- ssh config 的 Host 段全部用 chezmoi 的 age 加密放進 repo。`chezmoi init` 時貼 age key 才解密；留空就只部署通用設定，apply 照樣成功。
- 清掉現行內容裡的客戶資料，git 歷史不改寫。

加密 Host 段由 #455 實作、各組指定 key 由 #457 實作。

## Considered Options

| 做法 | 結果 | 為什麼 |
|---|---|---|
| key 照用途分（git 一把、連主機一把） | 不選 | 用途一樣的 key 可能屬於不同的人或公司：同樣是連主機，連自己的電腦和連客戶主機，出事的後果不同。照信任範圍分，一把 key 外洩時能說清楚要收回哪些地方 |
| key 照信任範圍分 | **選** | 出事時只影響同一個範圍；新的 key 或主機照「會波及誰」判斷就知道該用哪把 |
| Host 段分兩邊放：能公開的進 repo，其他寫在各台的 local 檔 | 不選 | 每加一台主機都要判斷「放哪邊」，local 檔還要在每台各寫一份 |
| Host 段放密碼管理器的筆記 | 不選 | config 的改動不在 git 裡，沒有 diff、沒辦法 review；沒有桌面的機器每次 apply 都要解鎖密碼管理器 |
| repo 只放通用設定，Host 段每台手寫 | 不選 | 每台新機器都要手寫一遍，換 tailnet 時每台各改一次 |
| Host 段全部用 age 加密進 repo | **選** | 改動照樣進 git 歷史；不信任的機器和 fork 的人留空 age key 就只拿到通用設定 |
| 用密碼保護的 age key（[chezmoi FAQ](https://www.chezmoi.io/user-guide/frequently-asked-questions/encryption/) 的做法：key 用密碼加密成 `key.txt.age` 放進 repo，`run_onchange_before` 腳本在第一次 init 時用 `chezmoi age decrypt --passphrase` 解開） | 不選 | 只問一次密碼、不用外部 `age`，但加密的 key 會公開放在這個 public repo：任何人都能下載，離線慢慢猜密碼，猜中就解得開加密檔的所有歷史版本。key 本來就存在密碼管理器，init 時貼一次 key，repo 裡就沒有 key |
| chezmoi 內建的 age 加上 init 時貼 key | **選** | 每個 chezmoi 能跑的平台都能解，不用另外裝 `age` |
| authorized_keys 從 GitHub 帳號的公鑰同步（只加不刪） | 不選 | GitHub 帳號的公鑰同時決定「誰能 push」和「誰能登入」：為了 push 放上去的公司 key、agent key 就順便能登入每台；只加不刪，收回要逐台做 |
| authorized_keys 由 repo 的公鑰清單加每台的 local 檔決定 | **選** | 能登入的 key 跟能 push 的 key 分開管；收回一把 key 是刪清單一行的 commit，各台下次 apply 就拿掉 |
| 改寫 git 歷史，清掉舊 commit 裡的客戶資料 | 不選 | 已經有人 clone 或 fork 走了，force push 擋不住；只清現行內容 |

## 代價

- **age key 要保管好。** 遺失就讀不到加密的 Host 段，所以存在密碼管理器；外洩的話，加密檔的所有歷史版本都能解開。
- **新 key 要等那台 apply 才能登入。** 清單加了一行，各台下次 apply 才寫進 authorized_keys；沒 apply 的那台還不認得它，收回時也一樣。
- **age key 留空的機器，authorized_keys 要手動放。** init 時留空是不信任的機器，chezmoi 不管它的 authorized_keys；要從自己的裝置 SSH 進去，得自己放公鑰。
- **清單以外的 key 寫在 local 檔。** 直接加進 authorized_keys 的行（例如 `ssh-copy-id`），下次 apply 會被拿掉。
- **每台新機器多三步。** 產自己的個人 key、用 `gh ssh-key add` 加到 GitHub（`gh` 沒有 `admin:public_key` scope 時要先補）、把公鑰加進 repo 的清單。
- **舊 commit 裡的客戶資料還在。** 只有現行內容乾淨。
- **貼上的 key 寫檔時會短暫出現在指令參數裡。** chezmoi 樣板的 `output` 不能接 stdin，key 只能當參數交給寫檔的 shell 或 PowerShell：寫檔那一瞬間，同一台的其他使用者能從 `/proc/<pid>/cmdline` 看到；Windows 開了 PowerShell script block logging 的話，會記進事件記錄。
