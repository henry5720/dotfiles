# 不用統一框架：官方工具加 mise 任務，官方缺的才自製

要讓別台或 tailnet 外的人用到某台的服務，之前靠 agent-config 的 `device-access`、`remote-access` 兩支自製 CLI。
它們把 Funnel、quick tunnel、SSH 轉發、Windows-MCP、CUA 收進同一個入口，結果：

- 兩支名字像、`up`／`down`／`ps` 重疊，`devices` 又跟 SSH config 重複，人和 agent 都分不清該叫哪支。
- 官方工具改參數或行為，框架就要跟著改；多支援或少支援一種服務，也要動框架。
- CUA 已改走 mise 的 `cua:remote`，框架裡的 CUA 分支是舊程式碼。

決定：不再用統一框架。承接 [ADR 0008](0008-reuse-official-tools.md)，分三層：

1. 官方工具能直接做的，直接用官方工具。
2. 人和 agent 都會重複做、容易做錯的組合，做成 dotfiles 的 mise 全域任務，照「想做的事」命名（例如 `cua:remote`），不照工具命名。`share`、`unshare`、`forward` 試做過就刪了：官方的 `tailscale funnel`、`cloudflared tunnel --url`、`ssh -N -L` 本來就前景跑、Ctrl+C 就收，包成背景任務反而要自己記狀態、自己收尾，所以改成文件裡的一行官方指令。
3. 官方缺的那一塊才自製，放進管那個工具用法的 skill（agent-config）。

「服務」的定義也一併統一：跑在某台、讓別台透過 port 或 stdio 使用的程式，見 [GLOSSARY](../../GLOSSARY.md)。

## 什麼情況才自製

要同時滿足：

- 官方工具和 mise 任務都組不出來，不是「組起來比較麻煩」。
- 缺口能講成一句話，並且已有一個實際用到的場景。

目前只剩一個：Windows-MCP 官方沒有「一個 MCP 入口接本機加好幾台」，所以 agent-config 保留 `windows-mcp-hosts`。
它只管這個多台入口和 `up`、`down`、`ps`、key，不包 CUA、Funnel、quick tunnel。
agent-config 有新缺口時，先回頭問上面兩層做不做得到，不是在 `windows-mcp-hosts` 裡加功能。

## Considered Options

- **維持統一框架**（agent-config [ADR 0001](https://github.com/henry5720/agent-config/blob/main/docs/adr/0001-remote-access-is-the-mcp-entry-for-hosts.md)，已被這份取代）：入口只有一個，但每個工具的差異都落在框架身上，維護成本跟工具數量一起長。
- **做一個通用 CLI 包所有工具**（`toolctl` 之類）：同樣的問題換個名字，ADR 0008 已決定不做。

## Consequences

- 沒有單一指令能列出所有服務的狀態，要看 `mise -C $HOME tasks ls --global` 找任務，各工具仍用自己的方式查詢。
- 沒有 mise 時，使用者仍能走官方路徑。
- `device-access`、`remote-access` 分兩步停用：先讓新路徑可用、舊的印 Deprecated，再移除（[agent-config #210](https://github.com/henry5720/agent-config/issues/210)）。
- `windows-mcp-hosts` 沿用舊 CLI 的配置路徑、`REMOTE_ACCESS_*`、state 目錄和 task 名，不改名：要遷移每台的私人設定與排程，沒有好處。
