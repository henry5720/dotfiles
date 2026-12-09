#!/bin/bash
set -euo pipefail

# 用途:用 TeamSync provider 的 GET /models 重新生成 opencode.json 的模型清單。
# ~/.config/opencode/opencode.json 由 chezmoi 樣板 home/.chezmoitemplates/opencode-json 產生,
# 清單在 sync-teamsync-models 標記之間;上游新增、改名或改方案時跑這支,不要手改。
# 用法:bash opencode-sync-teamsync-models.sh [--apply]
#   --apply 更新樣板後順便 chezmoi apply 到 ~/.config/opencode/opencode.json

LIVE=${OPENCODE_CONFIG:-$HOME/.config/opencode/opencode.json}
PROVIDER=${TEAMSYNC_PROVIDER:-codex-lb-gcp}

APPLY=0
[[ ${1:-} == --apply ]] && APPLY=1

[[ -f $LIVE ]] || { echo "找不到 $LIVE" >&2; exit 1; }

BASE=$(jq -r --arg p "$PROVIDER" '.providers[$p].settings.baseURL // empty' "$LIVE")
KEY=$(jq -r --arg p "$PROVIDER" '.providers[$p].settings.apiKey // empty' "$LIVE")
[[ -n $BASE && -n $KEY ]] || { echo "$PROVIDER 缺 baseURL/apiKey" >&2; exit 1; }

TEMPLATE=${OPENCODE_TEMPLATE:-$(cd "$(dirname "$(chezmoi source-path "$LIVE")")/../.." && pwd)/.chezmoitemplates/opencode-json}
[[ -f $TEMPLATE ]] || { echo "找不到樣板 $TEMPLATE" >&2; exit 1; }

BEGIN='{{/* sync-teamsync-models:begin */}}'
END='{{/* sync-teamsync-models:end */}}'
if ! grep -qF "$BEGIN" "$TEMPLATE" || ! grep -qF "$END" "$TEMPLATE"; then
  echo "樣板缺標記:$BEGIN / $END" >&2
  exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

curl -fsS --max-time 30 -H "Authorization: Bearer $KEY" "$BASE/models" -o "$tmp/models.json"

# visibility=list 才是上游給用戶端選的;hide 是內部模型(codex-auto-review、gpt-reserve 等)。
jq -S '
  .models
  | map(select(.visibility == "list"))
  | sort_by(.slug)
  | map({
      key: .slug,
      value: {
        name: .display_name,
        capabilities: {
          tools: true,
          input: ((.input_modalities // ["text"]) | map(select(. == "text" or . == "image"))),
          output: ["text"],
          reasoning: (
            if ((.supported_reasoning_levels // []) | length) > 0
            then { supported: true, effort: [.supported_reasoning_levels[].effort] }
            else { supported: false }
            end
          )
        },
        limit: { context: (.context_window // 272000), output: 128000 }
      }
    })
  | from_entries
' "$tmp/models.json" > "$tmp/models-pretty.json"

count=$(jq 'length' "$tmp/models-pretty.json")
if [[ $count -eq 0 ]]; then
  echo "上游沒有 visibility=list 的模型,樣板不動" >&2
  exit 1
fi

# jq 縮排 2 空白,去掉外層大括號後補 6 空白,讓 key 對齊 "models": { 底下。
sed '1d;$d' "$tmp/models-pretty.json" | sed 's/^/      /' > "$tmp/block"

awk -v begin="$BEGIN" -v end="$END" -v block="$tmp/block" '
  index($0, begin) { print; while ((getline line < block) > 0) print line; inblock = 1; next }
  inblock && index($0, end) { inblock = 0 }
  inblock { next }
  { print }
' "$TEMPLATE" > "$tmp/template"

mv "$tmp/template" "$TEMPLATE"

echo "已更新 $TEMPLATE:$count 個模型"
jq -r 'keys[]' "$tmp/models-pretty.json" | sed 's/^/  /'

if (( APPLY )); then
  chezmoi apply "$LIVE"
  echo "已套用到 $LIVE"
fi
