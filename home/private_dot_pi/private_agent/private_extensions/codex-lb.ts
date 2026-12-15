import type { ExtensionAPI, ProviderConfig, ProviderModelConfig } from "@earendil-works/pi-coding-agent";

const PROVIDER = "codex-lb";
const BASE_URL = "https://codex.teamsync.com.tw/backend-api/codex";
const CATALOG_URL = "https://codex.teamsync.com.tw/v1/models";
const KEY_TEMPLATE = "{{ .codexLbApiKey }}";
const TIMEOUT_MS = 12_000;
// gateway 沒有公布 output limit 時，這是 client 的單次輸出預算，不是模型規格。
const OUTPUT_BUDGET = 16_384;
const LEVELS = ["off", "minimal", "low", "medium", "high", "xhigh", "max"] as const;

type RecordValue = Record<string, unknown>;
const object = (value: unknown): RecordValue =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as RecordValue : {};
const positiveInteger = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value > 0;

export function catalogModels(payload: unknown): ProviderModelConfig[] {
  const data = object(payload).data;
  if (!Array.isArray(data) || data.length === 0) throw new Error("codex-lb：model list 為空或格式不正確");
  const seen = new Set<string>();
  return data.map((entry) => {
    const model = object(entry);
    const metadata = object(model.metadata);
    const capabilities = object(model.capabilities);
    const id = model.id;
    const contextWindow = metadata.context_window ?? model.context_length ?? capabilities.context_length;
    if (typeof id !== "string" || !id.trim() || seen.has(id) || !positiveInteger(contextWindow)) {
      throw new Error("codex-lb：model list 含無效 ID、重複 ID 或缺少 context window");
    }
    seen.add(id);
    const reasoning = model.supports_reasoning ?? capabilities.supports_reasoning;
    const images = model.supports_images ?? capabilities.supports_images;
    if (typeof reasoning !== "boolean" || typeof images !== "boolean") {
      throw new Error(`codex-lb：${id} 缺少 reasoning 或 image capability`);
    }
    const outputLimit = metadata.max_output_tokens ?? model.max_output_tokens ?? capabilities.max_output_tokens;
    if (outputLimit != null && !positiveInteger(outputLimit)) {
      throw new Error(`codex-lb：${id} 的 output limit 無效`);
    }
    const efforts = Array.isArray(metadata.supported_reasoning_levels)
      ? new Set(metadata.supported_reasoning_levels.map((level) => object(level).effort))
      : undefined;
    if (reasoning && (!efforts || !LEVELS.some((level) => efforts.has(level)))) {
      throw new Error(`codex-lb：${id} 缺少 Pi 支援的 reasoning level`);
    }
    return {
      id,
      name: typeof metadata.display_name === "string" ? metadata.display_name : id,
      reasoning,
      input: images ? ["text", "image"] : ["text"],
      contextWindow,
      maxTokens: Math.min(outputLimit ?? OUTPUT_BUDGET, contextWindow),
      // gateway 沒有價格資料；Pi 要求數值，所以填 0，不代表上游免費。
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      // 只開放 gateway 明列、且 Pi 認得的 effort；不把 ultra 等值偷偷映射成別的等級。
      ...(reasoning && { thinkingLevelMap: Object.fromEntries(LEVELS.map((level) => [
        level, efforts!.has(level) ? level : null,
      ])) }),
    };
  });
}

export default async function (pi: ExtensionAPI) {
  async function discover(signal?: AbortSignal, credential?: string): Promise<ProviderModelConfig[]> {
    let apiKey = credential;
    if (!apiKey) {
      // 沿用 chezmoi 已有的 secret；不寫入 extension、models.json 或 model cache。
      const result = await pi.exec("chezmoi", ["execute-template", KEY_TEMPLATE], { timeout: TIMEOUT_MS, signal });
      if (result.code !== 0 || !result.stdout.trim()) {
        throw new Error("codex-lb：無法從 chezmoi 讀取 API key，請檢查 codexLbApiKey");
      }
      apiKey = result.stdout.trim();
    }
    let response: Response | undefined;
    try {
      const timeout = AbortSignal.timeout(TIMEOUT_MS);
      response = await fetch(CATALOG_URL, {
        headers: { Authorization: `Bearer ${apiKey}`, originator: "codex_cli_rs", Accept: "application/json" },
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        redirect: "error",
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return catalogModels(await response.json());
    } catch (error) {
      // 不顯示 response body、headers 或 credential command 的 stdout/stderr。
      if (signal?.aborted) throw new Error("codex-lb：model list 更新已取消");
      if (error instanceof Error && error.message.startsWith("codex-lb：")) throw error;
      const status = response?.status;
      throw new Error(status && status >= 400
        ? `codex-lb：model list 回傳 HTTP ${status}`
        : "codex-lb：無法取得 model list（網路、逾時或 JSON 格式錯誤）");
    }
  }

  // async factory 讓啟動時的 model selection 與 --list-models 都拿到即時清單。
  // 失敗直接回報 extension error，不讀取或建立離線快照。
  let models = await discover();
  const config: ProviderConfig = {
    name: "TeamSync codex-lb",
    baseUrl: BASE_URL,
    api: "openai-responses",
    apiKey: `!chezmoi execute-template "${KEY_TEMPLATE}"`,
    authHeader: true,
    headers: { originator: "codex_cli_rs" },
    models,
    async refreshModels(context) {
      if (!context.allowNetwork) return models;
      const credential = context.credential?.type === "api_key" ? context.credential.key : undefined;
      const refreshed = await discover(context.signal, credential);
      if (context.signal.aborted) return models;
      // 移除舊版可能留下的 provider 快照；這個 extension 從不保存清單。
      if (await context.publish({ persist: null })) models = refreshed;
      return models;
    },
  };
  pi.registerProvider(PROVIDER, config);
  pi.registerCommand("codex-models", {
    description: "從 codex-lb 更新 model 清單（不保存離線快照）",
    async handler(_args, ctx) {
      const result = await ctx.modelRegistry.refresh({ providers: [PROVIDER], allowNetwork: true, force: true });
      const error = result.errors.get(PROVIDER);
      if (error || result.aborted) {
        ctx.ui.notify(`${error?.message ?? "codex-lb：更新已取消"}；本次 session 的已載入清單未更新。`, "error");
      } else {
        ctx.ui.notify(`codex-lb：已更新 ${models.length} 個 model；價格未提供，費用顯示不代表實際帳單。`, "info");
      }
    },
  });
}
