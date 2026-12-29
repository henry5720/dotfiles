# AGENTS.md

`home/` 要在一般 Linux 和原生 Termux 都能用 —— WSL 專屬的東西(`/mnt/c`、Windows 程式)不在
WSL 時必須安靜略過,不能報錯;要 apt 的東西(套件腳本、選裝工具選單)在非 Debian 系 Linux 也一樣。
樣板裡判斷 WSL、Debian 系用 `home/.chezmoitemplates/` 的 `is-wsl`、`is-debian`,不要各寫一份。chezmoi 自己執行的 sh 腳本(`run_`、`modify_`)一律是 `.tmpl`,
shebang 寫 `#!{{ lookPath "sh" }}`,否則 Termux 上找不到 `/bin/sh`。`script/ubuntu/` 只保證 Ubuntu,需要分 WSL／非 WSL 時用
`grep -qi microsoft /proc/version` 判斷。

Windows 主機(原生 Windows,WSL 的外層或沒有 WSL 的開發機)也用這個 repo,但只部署 `home/.chezmoiignore`
Windows 段白名單上的檔案:`home/` 新增的檔案預設不會到 Windows,Windows 專屬的檔案要在 Linux 段排除。
Windows 只跑 `home/.chezmoiscripts/` 的 `.ps1`(白名單放行 `*.ps1`),sh、python3 腳本絕不放行 —— 放行了 chezmoi
會拿去執行而失敗。`.ps1` 由 Windows PowerShell 5.1 跑(config 的 `[interpreters.ps1]`):語法要相容 5.1,
渲染結果只能有 ASCII,說明寫在樣板註解、中文訊息用 `.chezmoitemplates/ps1-text`。

文件、註解、commit message 一律用**繁體中文**。

## 新增工具或共用任務前

先查官方 CLI、既有工具組合和成熟替代方案，照 [`docs/architecture.md`〈新工具怎麼整合〉](docs/architecture.md#新工具怎麼整合)
的順序挑，第一個夠用的就停。
裝法照 ADR 0005，不為了寫 Task 換安裝器；共用任務不依賴 Skillshare 或 skill 腳本。
agent 的選用時機、授權與 SOP，以及 skill 流程要呼叫的腳本放 agent-config。改既有入口前先查依賴，驗過替代路徑再淘汰。

## 這個 repo 被切成兩半

`.chezmoiroot` 的內容是 `home`,所以:

- **`home/` 是 chezmoi 的地盤** —— 檔名前綴有語意(見下),會部署到家目錄
- **其餘 chezmoi 完全看不到** —— `script/`(手動腳本、測試、錄影)、`docs/`,
  以及這個 AGENTS.md

改 `home/` 底下 = 改會部署到家目錄的設定;改其他地方 = 只是 repo 內容,不影響任何機器。

Docker、swap、平板桌面刻意放 `script/`、不交給 chezmoi:它們會改系統設定或移除套件,不該在
`chezmoi apply` 時默默發生。不要把它們搬進 `run_` 腳本。

要 apply 時執行的 `run_` 腳本一律放 `home/.chezmoiscripts/` 第一層,**不要再分子資料夾**:
chezmoi 照完整路徑的字母序跑腳本,分了資料夾,靠檔名排的順序就亂掉。

加選裝工具 = `home/.chezmoidata/tool-table.yaml` 加一筆、`home/.chezmoitemplates/tool-menu` 加說明;裝完要設定、精簡要不要勾,照 `home/.chezmoi.toml.tmpl` 選單上方的註解。

## 檔名前綴是語意,不是命名風格

`home/` 底下的檔名決定部署結果,**改名等於改行為**:

| 前綴 / 後綴 | 效果 |
|---|---|
| `dot_` | 部署成 `.` 開頭 |
| `private_` | 權限收成 600(目錄 700) |
| `executable_` | 部署後帶 +x |
| `symlink_` | 部署成 symlink,檔案內容就是連結目標 |
| `.tmpl` | 先跑 Go template 再部署 |
| `modify_` | 部署成腳本的 stdout,現有檔案從 stdin 進來(用於 app 自己會寫的檔) |

⚠️ **新增要執行的腳本一定要加 `executable_`**,否則部署成 644 不可執行,而且不會報錯。

完整規則見 [Target types](https://www.chezmoi.io/reference/target-types/)。這張表是刻意留在
手邊的例外(`writing-for-humans` skill 說工具的通用用法不抄、連官方)—— 前綴弄錯是靜默改掉權限,
成本太高,不值得為了原則去翻文件。

## 秘密

**這個 repo 是公開的。** 秘密不進 git,一律在 `chezmoi init` 時問,值存在
`~/.config/chezmoi/chezmoi.toml`(repo 外),在 `.tmpl` 裡以 `{{ .someKey }}` 帶入。

新增一個秘密 = 在 `home/.chezmoi.toml.tmpl` 憑證那段的清單加一項 `(list "key" "提示文字" "預設值" (list "工具"…))`
(沒有預設值給 `""`;勾了其中一個工具才問,空的 `(list)` = 一定問),再從用到它的 `.tmpl` 引用。
沒問過的 key 不會寫進 `[data]`:引用的樣板要用 `index . "key"` 取值,或跟著工具被 `.chezmoiignore` 排除,
不然沒勾那個工具的機器 apply 會報 `map has no entry for key`。已經存過的值不會再問,
`chezmoi init --prompt` 也不會 —— `--prompt` 只重問用途與選單,`tools` 指令靠這個。

例外是 age key(解密 ssh Host 段與控制端私人服務配置):它不在憑證清單、不進 `[data]`,init 時寫成 chezmoi 設定目錄的 `key.txt`
(只有本人讀得到),config 的 `[age] identity` 指向它。因為 chezmoi 解密讀的是 identity 檔,不讀 `[data]`。
寫法和理由在 `home/.chezmoi.toml.tmpl` 那段的註解。

樣板寫錯是在 `chezmoi init` 時才炸 —— 平常 `chezmoi apply` 不會重新渲染 config 樣板,
所以這種錯很容易漏到新機器上才發現。改完一定跑下面的 `execute-template --init`。

## 怎麼驗證

```bash
chezmoi diff                                    # 輸出空的 = 家目錄與 repo 一致
chezmoi verify --exclude scripts                # 同上,只看 exit code(每次 apply 都跑的 run_ 腳本永遠算沒對齊)
chezmoi --no-tty execute-template --init \
  < home/.chezmoi.toml.tmpl                     # config 樣板能不能渲染
bash -n script/*/*.sh                           # 腳本語法(shellcheck 未安裝)
python3 -m unittest discover -s script/tests   # modify_、渲染快照等單元測試
bash script/tests/e2e.sh ubuntu                # 容器 e2e:全新 ubuntu:24.04 照 README 官方指令 init --apply
bash script/tests/e2e.sh termux                # 同上,termux/termux-docker:x86_64
bash script/tests/e2e.sh noroot                # 同上,ubuntu:24.04 一般使用者、沒有 sudo
```

單元測試由 `.github/workflows/unittest.yml` 在每個 PR 和 main 跑,先**不是**必須通過的 check。

macOS 沒有容器,改由 GitHub Actions 的 `.github/workflows/macos.yml` 在 macOS runner 上照 Runbook 那行
`init --apply`(精簡、完整各一次)再 `chezmoi verify`。改到 `home/` 的 PR 會自動跑,用 `gh pr checks` 看結果;
沒有 Homebrew、`/Applications` 已經有同名 app 這兩種情況 runner 測不到,要真機。

Linux、Termux 的容器 e2e 也有 CI:`.github/workflows/linux-e2e.yml` 在 `ubuntu-latest` 跑 ubuntu、noroot、termux 三組(改到 `home/**` 或 e2e 腳本才跑,沒改到就 skipped)。先**不是**必須通過的 check,穩定後再加進 ruleset。

容器 e2e 是改 `home/` 的 `run_` 腳本、套件清單、選單、externals、README 的安裝指令時唯一能從零驗證的
方法,三個目標都要過。需要 docker、能連外(會用 HTTPS 連 GitHub,不用 SSH key);
測的是工作目錄(含未 commit 的修改)加上 `AGENT_CONFIG_DIR` 指定的 agent-config checkout
(預設 `~/.config/skillshare`,找不到就直接失敗),不碰本機家目錄。agent-config 在容器裡是假 remote:
`playwright-extension-attach`、`windows-mcp-hosts` 從那份 checkout 複製真腳本,其他 skill 與腳本是 fixture 自己寫的假檔
(`script/tests/container.sh` 的 `make_fixtures`)。改 agent-config 這兩支腳本時,`AGENT_CONFIG_DIR` 指到自己的 worktree。
檢查清單與環境變數(`E2E_TAG`、`E2E_KEEP`、`AGENT_CONFIG_DIR`)寫在腳本開頭。要驗證從零安裝就跑 e2e,**不要拿自己的家目錄 `chezmoi init` 來試**。

準備合併或合併後部署驗收時，先讀 [`docs/agents/verification.md`](docs/agents/verification.md#合併與部署驗收)：哪些實機項目合併前驗、合併後 agent 怎麼 apply 驗收。
開完 PR 跑 `gh pr merge --auto --merge`，CI 全過 GitHub 自動合併。PR 的 `## 驗證` 有任何實機項目（合併前或合併後）時不設，由擁有人合併。
改到 Windows 會部署的檔案(白名單上的 target、`.chezmoiignore` 的 Windows 段、config 樣板的 windows 分支)時，跑相關單元測試與 Windows CI，依該文件[實機清單](docs/agents/verification.md#windows-實機清單)選與改動相關的項目。

照 spec 做(`/implement-spec`)時,每張 ticket 跑什麼、integration 分支併完後跑什麼,見 [`docs/agents/verification.md`](docs/agents/verification.md#照-spec-做implement-spec)。
不要在自己日常用的主機 apply 測試分支;那台的 `chezmoi diff` 只看、不套用。

改完 `home/` 底下的檔案要 `chezmoi apply` 才生效。**不要直接改家目錄那份**:不會回到 repo,
下次 apply 還會被蓋掉。真的動了家目錄那份就 `chezmoi re-add` 收回來。

## 文件放哪

README、`docs/`、工具用法、設定檔註解的通則在 `writing-for-humans` skill;這裡只補這個 repo 的。

新內容照「讀者什麼時候打開」放(用詞見 `GLOSSARY.md` 的「文件」),人和 agent 讀同一份:

| 類別 | 什麼時候打開 | 放在 |
|---|---|---|
| README | 第一次看到這個 repo | `README.md` 只放四樣:是什麼和為什麼(含主截圖)、安裝一行、裝完之後去哪(工具一覽、操作已配置主機、改設定與更新)、文件索引(只列情境文件與入口文件,工具經 `docs/tools.md`);結尾一行連 `docs/architecture.md` 與這份 |
| Runbook | 裝一台新機器,從頭走到尾一次 | `docs/new-machine-setup.md` |
| 日常操作 | 裝完之後想改點什麼 | `docs/after-install.md`(標題〈改設定與更新〉) |
| 工具文件 | 用某個工具、查它的坑 | `docs/tools/<選裝工具表的 key>.md`(不在工具表的用指令名),`docs/tools.md` 的索引連過去 |
| 情境文件 | 要完成一件事(可能跨好幾個工具)、遇到某個情境 | `docs/how-to/<檔>.md`;一件事拆成好幾份就開子資料夾、放 README 當入口(例如 `remote-access/`),README 索引連過去 |
| 說明 | 要改或 fork 這個 repo,想知道它怎麼組成、各部分誰管 | `docs/architecture.md`(repo 結構、fork 清單、agent 環境誰管什麼);太長拆進 `docs/architecture/` |
| 背景與決策 | 想知道為什麼這樣做 | `docs/adr/`、`docs/research/`(選型比較也放這) |
| 改這個 repo | 要改 repo、照 issue 做事 | `docs/agents/`、`docs/issue-lifecycle.md` |

`docs/` 最上層只放 README 直接連的入口:Runbook、日常操作、工具一覽(`docs/tools.md`)、
操作已配置主機(`docs/configured-host.md`),外加 `docs/architecture.md`、`docs/issue-lifecycle.md`。其他新文件進上表的資料夾,
主題沒有合適的資料夾就開一個新的。

- 只有 agent 要遵守的限制:每次都要守的寫在這份 AGENTS.md(或 Runbook「交給 coding agent」那段 prompt);只在特定任務才要讀的放 `docs/agents/`,由這份連過去
- Runbook 裡某一步太長(例如整張對照表),拆成情境文件,Runbook 只留一行連結
- 搬檔案、改名或改標題(錨點會跟著變)後跑連結檢查,兩個 repo 之間的網址一起查;agent-config 斷的到 agent-config 開 PR 修:
  `AGENT_CONFIG_DIR=<agent-config checkout> python3 -m unittest script/tests/test_links.py`(不設就用 `~/.config/skillshare`)

- 哪個檔部署到哪、依賴、fork 前要改什麼寫在 `docs/architecture.md`,不放 README
- 改安裝流程、`run_` 腳本、template、externals 之前,先查 chezmoi 官方文件([chezmoi.io](https://www.chezmoi.io/)
  或 context7)有沒有現成做法,有就照官方做;偏離官方時,在那個檔案的註解或 issue 寫下理由。
  這個 repo 曾經自己寫一支安裝腳本重做官方一行指令就有的事(#168)
- 改某個工具的裝法(新增、換裝法、標或拿掉「裝不了」)之前,也查那個工具自己的官方安裝文件:
  每個 OS 怎麼裝、裝到哪、怎麼更新。裝法照 [ADR 0005](docs/adr/0005-install-method-by-tool-kind.md) 分;
  結論附出處 URL 寫進 issue,原因是「還沒做」的「裝不了」要附 issue 編號。herdr 在 Windows 標了「沒有 Windows 版」,
  沒人回頭查,其實早就有(#309)
- `docs/superpowers/` 是歷史紀錄(當初的 spec / plan),**不是現況**,別當根據

## 註解樣式

看檔案是哪一種,兩種不要互相看齊:

- **設定檔**(`home/dot_zshrc`、`home/private_dot_ssh/private_config.tmpl`、
  `private_config.yaml.tmpl`)—— 一堆彼此無關的設定並排、會跳著找,
  用 `# ===` 橫幅 + 編號當目錄
- **流程腳本**(`script/` 底下的 `.sh`、`home/.chezmoiscripts/run_*`)—— 從上到下跑一次、步驟有先後,用純 `# 1.` `# 2.` 編號。
  橫幅會讓步驟看起來像可以各自獨立看的模組,但這裡順序就是全部
- **例外:測試**(`script/tests/`)—— 雖然放在 `script/`,但是一堆檢查並排、要找某一項時是跳著讀,
  用 `# ===` 橫幅

判準不是長度,是「跳著讀」還是「一路讀到底」。

## Agent skills

### Issue tracker

issue 和 spec 放在這個 repo 的 GitHub Issues,用 `gh` CLI。issue 從待接到完成在 GitHub 上留什麼見 [`docs/issue-lifecycle.md`](docs/issue-lifecycle.md)。
照 issue 做事(`/implement`、`/implement-spec`)時,認領、卡住、結案照 `docs/agents/issue-tracker.md` 的「照 ticket 做事」。

### Triage labels

用預設 label:`needs-triage`、`needs-info`、`ready-for-agent`、
`ready-for-human`、`wontfix`。
細節見 `docs/agents/triage-labels.md`。

### Domain docs

這是 single-context repository。有根目錄 `GLOSSARY.md` 和相關的 `docs/adr/` 就先讀。
細節見 `docs/agents/domain.md`。
