import assert from "node:assert/strict";
import { test } from "node:test";
import extension, { catalogModels } from "../../home/private_dot_pi/private_agent/private_extensions/codex-lb.ts";

const entry = (id = "test-model", overrides = {}) => ({
  id,
  supports_reasoning: true,
  supports_images: true,
  metadata: {
    display_name: "測試模型",
    context_window: 500000,
    max_output_tokens: null,
    supported_reasoning_levels: ["low", "medium", "high", "xhigh", "max", "ultra"].map(effort => ({ effort })),
  },
  ...overrides,
});
const catalog = (...entries) => ({ data: entries.length ? entries : [entry()] });

function harness() {
  const registrations = [];
  const commands = new Map();
  const executions = [];
  return {
    registrations, commands, executions,
    pi: {
      async exec(...args) { executions.push(args); return { code: 0, stdout: "fixture-secret\n", stderr: "" }; },
      registerProvider(id, config) { registrations.push({ id, config }); },
      registerCommand(name, config) { commands.set(name, config); },
    },
  };
}

function mockFetch(t, implementation = async () => Response.json(catalog())) {
  const original = globalThis.fetch;
  globalThis.fetch = implementation;
  t.after(() => { globalThis.fetch = original; });
}

// === 清單 metadata，不從模型名稱猜能力 ===
test("採用 gateway context、image 與 reasoning metadata，限制 Pi 可選 effort", () => {
  const [model] = catalogModels(catalog());
  assert.equal(model.contextWindow, 500000);
  assert.deepEqual(model.input, ["text", "image"]);
  assert.equal(model.maxTokens, 16384);
  assert.equal(model.thinkingLevelMap.off, null);
  assert.equal(model.thinkingLevelMap.minimal, null);
  assert.equal(model.thinkingLevelMap.xhigh, "xhigh");
  assert.equal(model.thinkingLevelMap.max, "max");
  assert.equal(model.thinkingLevelMap.ultra, undefined);
});

test("明列的 output limit 與 text-only 能力不被預設值蓋掉", () => {
  const [model] = catalogModels(catalog(entry("text", {
    supports_images: false, supports_reasoning: false,
    metadata: { context_window: 20000, max_output_tokens: 8000 },
  })));
  assert.deepEqual(model.input, ["text"]);
  assert.equal(model.maxTokens, 8000);
  assert.equal(model.reasoning, false);
  assert.equal(model.thinkingLevelMap, undefined);
});

test("能力也能從 capabilities 讀取，輸出預算不超過 context", () => {
  const [model] = catalogModels(catalog({ id: "small", capabilities: {
    context_length: 4000, supports_reasoning: false, supports_images: false,
  } }));
  assert.equal(model.maxTokens, 4000);
});

test("拒絕空清單、重複 ID 與不完整 metadata，不用假規格補洞", () => {
  for (const payload of [
    {}, { data: [] }, catalog(entry(), entry()), catalog(entry("")),
    catalog(entry("missing-context", { metadata: {} })),
    catalog(entry("missing-capability", { supports_images: undefined })),
    catalog(entry("bad-limit", { metadata: { context_window: 20000, max_output_tokens: -1 } })),
    catalog(entry("unknown-effort", { metadata: { context_window: 20000, supported_reasoning_levels: [{ effort: "ultra" }] } })),
  ]) assert.throws(() => catalogModels(payload), /codex-lb/);
});

// === 啟動、更新、失敗與 credential 不落盤 ===
test("啟動先 discovery，再註冊 provider；credential command 不含 key", async (t) => {
  const h = harness();
  mockFetch(t, async (url, options) => {
    assert.equal(url, "https://codex.teamsync.com.tw/v1/models");
    assert.equal(options.headers.Authorization, "Bearer fixture-secret");
    assert.equal(options.redirect, "error");
    assert.ok(options.signal instanceof AbortSignal);
    assert.equal(h.registrations.length, 0);
    return Response.json(catalog());
  });
  await extension(h.pi);
  const { id, config } = h.registrations[0];
  assert.equal(id, "codex-lb");
  assert.equal(config.api, "openai-responses");
  assert.equal(config.headers.originator, "codex_cli_rs");
  assert.equal(config.apiKey, '!chezmoi execute-template "{{ .codexLbApiKey }}"');
  assert.equal(JSON.stringify(config).includes("fixture-secret"), false);
  assert.deepEqual(h.executions[0].slice(0, 2), ["chezmoi", ["execute-template", "{{ .codexLbApiKey }}"]]);
  assert.ok(h.commands.has("codex-models"));
});

test("網路或 HTTP 錯誤不註冊舊清單，也不暴露 response body", async (t) => {
  mockFetch(t, async () => new Response("fixture-secret", { status: 401 }));
  const h = harness();
  await assert.rejects(extension(h.pi), error => /HTTP 401/.test(error.message) && !error.message.includes("fixture-secret"));
  assert.equal(h.registrations.length, 0);
});

test("JSON 錯誤不把原始 body 寫進錯誤訊息", async (t) => {
  mockFetch(t, async () => new Response("fixture-secret", { status: 200 }));
  await assert.rejects(extension(harness().pi), error => /JSON/.test(error.message) && !error.message.includes("fixture-secret"));
});

test("讀不到 credential 時，不發送網路請求，也不輸出 stderr", async (t) => {
  mockFetch(t, async () => { assert.fail("不應發送請求"); });
  const h = harness();
  h.pi.exec = async () => ({ code: 1, stdout: "", stderr: "fixture-secret" });
  await assert.rejects(extension(h.pi), error => /API key/.test(error.message) && !error.message.includes("fixture-secret"));
});

test("cache-only refresh 不讀離線快照，也不發送請求", async (t) => {
  let calls = 0;
  mockFetch(t, async () => { calls++; return Response.json(catalog()); });
  const h = harness();
  await extension(h.pi);
  const models = await h.registrations[0].config.refreshModels({ allowNetwork: false, stored: { models: [entry("stale")] } });
  assert.equal(calls, 1);
  assert.equal(models[0].id, "test-model");
});

test("線上 refresh 更新增刪的 ID，移除舊快照而不保存新清單", async (t) => {
  let calls = 0;
  mockFetch(t, async () => Response.json(catalog(entry(++calls === 1 ? "old" : "new"))));
  const h = harness();
  await extension(h.pi);
  const publications = [];
  const models = await h.registrations[0].config.refreshModels({
    allowNetwork: true, signal: new AbortController().signal,
    credential: { type: "api_key", key: "fixture-secret" },
    async publish(value) { publications.push(value); return true; },
  });
  assert.deepEqual(models.map(model => model.id), ["new"]);
  assert.deepEqual(publications, [{ persist: null }]);
  assert.equal(h.executions.length, 1);
});

test("取消 refresh 不發布新清單", async (t) => {
  mockFetch(t);
  const h = harness();
  await extension(h.pi);
  const controller = new AbortController();
  globalThis.fetch = async (_url, options) => {
    controller.abort();
    options.signal.throwIfAborted();
  };
  await assert.rejects(h.registrations[0].config.refreshModels({
    allowNetwork: true, signal: controller.signal,
    credential: { type: "api_key", key: "fixture-secret" },
    async publish() { assert.fail("取消後不應發布"); },
  }), /已取消/);
});

test("手動更新失敗明確告知未更新，不報成功", async (t) => {
  mockFetch(t);
  const h = harness();
  await extension(h.pi);
  const notifications = [];
  await h.commands.get("codex-models").handler("", {
    modelRegistry: { async refresh(options) {
      assert.deepEqual(options, { providers: ["codex-lb"], allowNetwork: true, force: true });
      return { aborted: false, errors: new Map([["codex-lb", new Error("HTTP 503")]]) };
    } },
    ui: { notify(...args) { notifications.push(args); } },
  });
  assert.match(notifications[0][0], /未更新/);
  assert.equal(notifications[0][1], "error");
});
