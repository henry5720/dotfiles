# opencode

## 為什麼裝

這個 repo 管的是 opencode 的設定檔。
`~/.config/opencode/opencode.json`(權限 600)由 `home/dot_config/opencode/modify_private_opencode.json.tmpl` 產生,
兩方共用:

```text
opencode.json
  ├─ providers、model、agents、plugins、instructions… ── 本 repo 說了算,每次 apply 整份蓋回 repo 版
  └─ mcp ──────────────────────────────────────────── skillshare 寫(agent-config 的 mcp.yaml),apply 原樣保留
```

`modify_` 的做法:整份照 repo 的版本輸出,只有 `mcp` 換回現有檔案裡的那段
(誰寫哪一段見 agent-config 的[〈誰寫哪一段〉](https://github.com/henry5720/agent-config/blob/main/docs/mcp/README.md#誰寫哪一段))。

- 鍵名照 OpenCode 2(#407):V1 的 `provider`、`agent`、`plugin`、`permission`、`small_model` 都標 deprecated。
  不知道 V1 的鍵在 V2 怎麼寫時,把 V1 設定丟給 `opencode debug config`,它會印出換算後的 V2 寫法。
- `plugins`(`opencode-wakatime`、`oh-my-opencode-slim`)是 opencode 自己的 plugin,跟 Claude 的 `/plugin` 無關。
- `model`、`agents.title.model`(V1 的 `small_model`)取自 `oh-my-opencode-slim.json` 目前 preset 的 orchestrator 與 explorer。
- `oh-my-opencode-slim.json`(agent 與 preset 設定)也由這個 repo 管,**整份覆蓋**,不是 modify 樣板。
  每個角色該配哪個模型、怎麼判斷配得對不對,見[〈角色與模型配置判準〉](../research/omo-slim-model-selection.md)。
- 內建的 `explore`、`general` 由 oh-my-opencode-slim 的 `replaceBuiltinSubagents`(預設 true)藏起來,這裡不關。
- `instructions` 引用 `~/.config/opencode/commit-instructions.md`,那是指到 agent-config 的 symlink,
  見 [架構〈規則〉](../architecture.md#規則)。
- 要加 MCP 不是改這裡,見 agent-config 的 [docs/mcp.md](https://github.com/henry5720/agent-config/blob/main/docs/mcp/README.md)。
  chrome-devtools 等 MCP 的版本也釘在 `mcp.yaml`,升級改那裡再 `skillshare sync mcp -g`。

### provider 與 API key

自訂 base URL 的 `codex-lb-gcp` provider 寫在 repo 裡,所以不能只靠 `opencode auth login`。
API key 是 `chezmoi init` 時問的 `codexLbApiKey`,只存在 repo 外的 `~/.config/chezmoi/chezmoi.toml`;
之後要改見[改設定與更新](../after-install.md#憑證與-git-身分寫進哪裡)。

fork 這個 repo 時要換掉 provider 的 base URL,並在 `chezmoi init` 輸入自己的 key。
不要把渲染後的 `~/.config/opencode/opencode.json` 收回 repo,那份含明文 key。

### 為什麼拿掉 sequential-thinking

以前也寫在這份設定裡:Anthropic 從 2025-12 起建議改用 extended thinking 取代,而且長 session 記憶體會漲到 10GB 以上。

## 選供應商

所有 provider（`opencode-go`、`codex-lb-gcp`、`openai`）放同一份設定，開著就能選：

| 要用 | 怎麼選 |
|---|---|
| 預設：`opencode-go` preset（個人方案） | 直接 `opencode` |
| 公司（`codex-lb-gcp`）、OpenAI | session 內 `/preset` 選 `teamsync`（公司）或 `openai`，整組角色一起換 |
| 只換主模型 | session 內 `/models`，只影響當前 session，不改設定 |
| 單次指定 | `opencode run --model <provider/model>` |

⚠️ 沒有東西擋公司 gateway：個人用途選錯 preset 或 model，會用到公司額度。
`/preset` 選 Global default 會改設定檔，見下面〈坑〉。

## 常用指令

### 改完怎麼驗證

這個檔含明文 API key,不要直接 `cat`:

```bash
chezmoi cat ~/.config/opencode/opencode.json | jq empty   # JSON 合法嗎
chezmoi apply ~/.config/opencode/opencode.json
opencode mcp list                                        # 看有沒有 connected
```

## 坑

- ⚠️ installer 或 opencode 自己寫進 `mcp` 以外的設定,下次 `chezmoi apply` 會被蓋回 repo 版,**而且不出聲**。
  要留住就改 repo 那份再 apply。
- ⚠️ `/preset` 選 Global default 會直接改家目錄那份 `oh-my-opencode-slim.json`,下次 `chezmoi apply` 就沒了。
  改完跑 `chezmoi diff` 看有沒有漂移。
- 打 `codex-lb-gcp` 常回 `model_not_found: The '<model>' model is not supported when using Codex with a ChatGPT account`,
  同時段 `codex exec` 卻都成功:gateway 只把帶 Codex `originator` header 的請求當 Codex 用戶端,OpenCode 2 不帶。
  provider 的 `headers` 已經補上 `originator: codex_cli_rs`;換 gateway 或改 provider 時別拿掉。
  2026-11-28 在 company-ec2 用記錄 proxy 重放同一份請求逐個 header 試出來的(#407)。
- slim 自己更新了、OpenCode 卻還停在舊版:oh-my-opencode-slim 不鎖版本又開了 `autoUpdate`,
  OpenCode 本身卻要另外升:Linux、macOS 跑 `opencode upgrade`,Windows 用 mise 裝的要 `mise upgrade`。slim 哪天把 `engines.opencode` 拉高,
  沒升的機器就載不到 slim(#204 當時就是這樣)。Windows 上 `opencode upgrade` 認不出 mise 裝的,一定要用 `mise upgrade`。
- 剛 apply 完、第一次跑 `opencode debug agents` 看不到 oh-my-opencode-slim 的 agent(只有 build、plan、explore、general):
  OpenCode 2 的背景服務在 plugin 還沒下載完時就起來了。等 `~/.cache/opencode/npm/oh-my-opencode-slim@latest` 出現,
  `opencode service restart` 再看。2026-11-28 在 company-ec2 實測(#407)。

## 更多

- [OpenCode](https://opencode.ai/docs)：官方文件
