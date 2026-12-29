# omo-slim 的角色與模型配置判準

> 後續（[#512](https://github.com/henry5720/dotfiles/issues/512)）：ai-profile 的四個入口與 `routes/personal` 已拿掉，改用 `codex --profile personal` 與 opencode 的 `/models`、`/preset`，見 [codex](../tools/codex.md)、[opencode](../tools/opencode.md)。下面是拿掉前的紀錄。

改 `~/.config/opencode/oh-my-opencode-slim.json` 時，每個角色該配哪個模型、怎麼判斷配得對不對。
判準與出處在這裡；改完照〈檢查清單〉走一次，不用每次重新查。

設定檔的 source 是這個 repo 的 `home/dot_config/opencode/oh-my-opencode-slim.json`。
家目錄那份不是 source，`chezmoi apply` 會蓋掉。

## 角色要什麼能力

| 角色 | 幹嘛 | 模型要點 | 變體 |
|---|---|---|---|
| orchestrator | 拆工、派工、整合結果，同時自己寫主要程式 | 日常最好用的全才 coding 模型；推理夠深、指令遵循要穩 | medium～high |
| oracle | 架構決策、難 bug、審查 | 最強推理，成本不敏感 | high～max |
| explorer | 偵察 codebase、搜尋、平行探路 | 快、便宜、token 成本低；品質夠用就好 | low～high |
| designer | UI/UX | 多模態、UI/UX 判斷力強 | medium |
| fixer | 有邊界的機械實作 | 快、便宜、能照指示改 | low～high |
| council | 多模型共識 | 整合者要強推理；席次彼此不同才有交叉價值 | high～max |
| observer | 看圖、看 PDF | 多模態 | — |

一句話版本：**貴的留給 oracle 與 council，orchestrator 要全才，explorer 與 fixer 用便宜的**。

## 配額才是瓶頸

opencode-go 給的每個模型各自有「每 5 小時／每月」的請求上限（帳號頁面的 Usage limits 看得到，會隨方案更新）。
選模型除了品質還要看它吃哪個模型的額度：

- **orchestrator**：主 session 每個回合都經過它 → 請求上限是主要瓶頸，挑上限高的。
- explorer / fixer：被叫很多次，但用便宜快的模型，上限通常不是問題。
- oracle / designer / observer：叫得少 → 挑品質最好的，上限差一點沒關係。
- 額度用完時 omo-slim 會自動換到 preset 裡的下一個 model（`fallback`），所以「主模型 + 候補」比「只放一個」耐操。

我們用到的幾個（2026-12-09 實測，`Est. requests / 5 hr`、月請求、每 1M token in/out）：

| 模型 | /5hr | /月 | in/out | 配給 |
|---|---|---|---|---|
| minimax-m3 | 3,210 | 9,620 | $0.3/$1.2 | 不用（上游原始映射；2026-12-09 實際用起來慢又難用，換掉） |
| glm-5.3 | 2,640 | 5,280 | $1.4/$4.4 | orchestrator |
| qwen3.8-max | 162 | 647 | $2/$6 | oracle |
| gemini-4-argon | 142 | 566 | $4/$20 | designer 主模型 |
| mimo-v2.6-pro | 3,260 | 13,000 | $0.435/$0.87 | designer 候補、observer |
| gpt-6-luna | 4,230 | 16,900 | $0.1/$0.5 | explorer、fixer 候補 |
| deepseek-v4.1-flash | 43,300 | 86,700 | $0.15/$0.6 | explorer、fixer 主模型 |
| claude-haiku-5-5 | 3,850 | 15,400 | $0.1/$0.5 | 備用（沒用上，單價最低） |

量最多的是 deepseek-v4.1-flash（86,700/月）、hy4-flash（121,000/月）、muse-spark contributor（90,600/月）、mimo-v2.6-flash（60,200/月）；
量最少的是 kimi-k3（392/月）、gemini-4-argon（566/月）、qwen3.8-max（647/月）。
要換模型前先看一次帳號頁面的表，這份文件裡的數字會過期。

## 區域限制：有些模型叫不動

OpenCode Go 的隱私設定（console 的 `settings/privacy#regions`）決定哪些模型能用：
**歐美永遠開通**，Global 才會額外放行託管在其他地區的模型（不改 API 端點，也不保證資料落地）。

2026-12-09 實測（`opencode run --standalone -m opencode-go/<id> "reply exactly: ok"`）：

| 區域設定 | 被擋 | 擋的訊息 |
|---|---|---|
| 只開歐美 | `deepseek-v4.1-flash`、`deepseek-v4-pro`、`longcat-2.5` | `This OpenCode Go model is hosted outside Europe and the United States.` |
| Global（2026-12-09 已改） | 無 | — |

這是帳號層級的設定，不是機器的問題 —— 在哪台機器都一樣擋。
**改回只開歐美會讓 explorer / fixer 的主模型死掉**，所以那兩個角色的候補鏈第一個是 gpt-6-luna（歐美可用的快模型）。

## 出處

### 上游官方

- [opencode-go preset](https://github.com/alvinunreal/oh-my-opencode-slim/blob/master/docs/presets/opencode-go-preset.md)：安裝器產生的映射，可以當 baseline。
  Orchestrator `minimax-m3`(thinking)、Oracle `qwen3.8-max`(xhigh)、Explorer `deepseek-v4.1-flash`(high)、
  Designer `kimi-k2.7-code`、Fixer `deepseek-v4.1-flash`(high)、Observer `mimo-v2.5`。
- [configuration.md](https://github.com/alvinunreal/oh-my-opencode-slim/blob/master/docs/configuration.md)：
  `model` 可以是單一 `provider/model`，也可以是**有序候補鏈**（陣列元素是 ID 或 `{ id, variant }`）；
  `variant` 是 provider 自己的變體名（例如 `thinking`、`high`），**換模型就要換變體**；
  `disabled_agents` 預設含 `observer`；沒設定模型的角色會走一般優先序（實測是沿用 orchestrator 的模型）。
- [preset-switching.md](https://github.com/alvinunreal/oh-my-opencode-slim/blob/master/docs/presets/preset-switching.md)：
  `/preset` 的 **Global default 會直接改設定檔**，所以改完家目錄那份會跟 repo 漂移。

### 作者與社群

- 維護者 alvinunreal 在 [issue #275](https://github.com/alvinunreal/oh-my-opencode-slim/issues/275)：
  Orchestrator 該是日常最好用的 coding 模型；Oracle 該是最強推理（Opus 或高推理變體）；
  Explorer／Fixer／Librarian 優先 token 速度、品質能接受就好；Designer 目前 Gemini 領先。
- 協作者 mhenke 在 [discussion #751](https://github.com/alvinunreal/oh-my-opencode-slim/discussions/751) 的分工表：
  orchestrator 強推理、council 要能整合、oracle 放深推理、designer 要 UI/UX 判斷力強、explorer／fixer 放快而便宜的。
- 社群整理（[prompts.brightcoding.dev](https://www.prompts.brightcoding.dev/blog/stop-wasting-tokens-on-monolithic-ai-agents-use-oh-my-opencode-slim-instead)）：
  同一組原則 —— Orchestrator 最強全才、Oracle／Council 保留頂級推理、Explorer／Librarian／Fixer 快而便宜、Designer 看 UI/UX 判斷力。

## 目前這台的配置

`presets.opencode-go`，`preset` 欄位 = `opencode-go`（2026-12-09 實測 `opencode debug agents --standalone`）。

| 角色 | 模型 | 變體 | 對照判準 |
|---|---|---|---|
| orchestrator | `opencode-go/glm-5.3` | high | 符合：全才、額度夠；上游的 minimax-m3 實際用起來慢又難用，拿掉 |
| oracle | `opencode-go/qwen3.8-max` | xhigh | 符合：留最強的給它；叫得少，647/月夠用 |
| explorer | `opencode-go/deepseek-v4.1-flash` → `opencode-go/gpt-6-luna` | high → low | 符合：上游 opencode-go preset 就是 deepseek-v4.1-flash(high)；量最大（86,700/月） |
| designer | `opencode-go/gemini-4-argon` → `opencode-go/mimo-v2.6-pro` | medium → — | 符合：gemini 的 UI 判斷力；額度只有 566/月，候補給量大的 |
| fixer | `opencode-go/deepseek-v4.1-flash` → `opencode-go/gpt-6-luna` | high → medium | 符合：同上游；gpt-6-luna 是歐美可用的同等價位快模型 |
| council | 沒設定 → 實際沿用 orchestrator 的 `glm-5.3`（無變體） | — | 偏離：共識整合不該跟主模型同型 |
| councillor-terra／sol／luna | `codex-lb-gcp/gpt-6.2-astra`／`gpt-6.2-sol`／`gpt-6-luna` | high | 席次是全域設定，兩個 preset 共用，所以混用公司 gateway |
| observer | `opencode-go/mimo-v2.6-pro` | — | 有配但預設不啟用（`disabled_agents` 預設含 observer） |

個人 route（`opencode-personal`）固定鏡射 **teamsync**（公司 lineup），把 provider 前綴換成 `openai/`：
`openai/gpt-6.2-astra`、`openai/gpt-6.2-sol`、`openai/gpt-6-luna`；席次來自 `council.default_preset`（teamsync）。
樣板只取候補鏈的鏈頭，變體不會帶過去。

### 為什麼上次會壞

兩個原因疊在一起：

1. **ID 下架**：上游那份 opencode-go preset 還寫著 `designer: opencode-go/kimi-k2.7-code`、`observer: opencode-go/mimo-v2.5`，
   這兩個 ID 已經不在 opencode-go 目錄裡（2026-12-09 用 `opencode models` 實測）。
2. **區域擋**：上游的 explorer / fixer 用 `deepseek-v4.1-flash`，在只開歐美的區域設定下完全叫不動（見〈區域限制〉）。

上游 preset 會跟著目錄與方案一起變，所以不能照抄，要照判準自己配，再用候補鏈扛住換血與擋。

## 檢查清單

1. `opencode models` 看要用的 ID 還在不在。目錄會換血，這是過期最常見的原因。
2. `opencode run --standalone -m opencode-go/<id> "reply exactly: ok"` 實測一次。目錄裡有 ≠ 叫得動（區域擋）。
3. 看帳號頁面的 Usage limits：這個角色的呼叫量配得動嗎？orchestrator 尤其要看。
4. 變體名稱跟著模型走：`minimax-m3` 只有 none／thinking、`glm-5.3` 只有 low／high／max、`kimi-k3` 只有 max。
5. 改的是 repo 那份；改完 `chezmoi apply` 才會到家目錄。
6. 看生效值：`opencode debug agents --standalone`。**不加 `--standalone` 會讀到背景服務的舊設定**。
7. `oh-my-opencode-slim doctor` 看 preset 有沒有被認到、有沒有警告。
8. 花錢的檢查：oracle 與 council 用最貴的、explorer 與 fixer 用最便宜的。

## 坑

- `/preset` → Global default 直接寫家目錄那份 `~/.config/opencode/oh-my-opencode-slim.json`。
  下次 `chezmoi apply` 會蓋回去，而且不出聲。改完跑 `chezmoi diff` 看有沒有漂移，要留就改 repo 那份再 apply。
- `model` 陣列是**有序候補鏈**：前一個不能用（額度用完、限流、已下架、provider 掛掉）才往下一個跳。
  `variant` 對整條鏈是同一個；候補鏈要各自不同的變體，就寫 `{ "id": ..., "variant": ... }`。
- `opencode-work` 會設 `OH_MY_OPENCODE_SLIM_PRESET=teamsync`：工作機走 teamsync preset（公司 gateway 的
  `codex-lb-gcp/*`），不是 opencode-go。`opencode-personal` 走 `routes/personal/` 另一份設定檔。
- observer 預設停用（`disabled_agents` 預設 `["observer"]`），只在 `disabled_agents` 移除時才真的跑。
- `council.presets` 是**全域**的，不是 per-preset；席次模型不會跟著 preset 換。
- 個人 route 的樣板固定鏡射 teamsync，**不要改成跟著 active preset**：換成 `openai/` 之後只有 OpenAI 自家的
  模型成立，active preset 若是 opencode-go，鏡射會變成不存在的 `openai/glm-*`。
- 這台機器的 opencode-go 訂閱只認 opencode-go 目錄裡的模型（2026-12-09 共 31 個 ID，含 free 的）；
  `codex-lb-gcp` 與 `openai` 是另外的憑證。
