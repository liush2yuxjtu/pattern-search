"use strict";

const assert = require("node:assert/strict");
const { once } = require("node:events");
const vm = require("node:vm");

const base = new URL(process.argv[2]);
assert.equal(base.protocol, "http:");
assert.equal(base.hostname, "127.0.0.1");

function localFetch(path, options) {
  const url = new URL(path, base);
  assert.equal(url.origin, base.origin);
  return fetch(url, { ...options, redirect: "error", signal: AbortSignal.timeout(4000) });
}

async function loadScript(path) {
  const response = await localFetch(path);
  assert.equal(response.status, 200);
  return new vm.Script(await response.text(), { filename: path });
}

async function mountPage(scripts, storage, supportsNavigator) {
  const button = new EventTarget();
  const attributes = new Map();
  button.hidden = true;
  button.setAttribute = (name, value) => attributes.set(name, value);
  const status = { dataset: {}, textContent: "WebMCP" };
  const elements = {
    "[data-at-theme-toggle]": button,
    "[data-at-webmcp]": status,
  };
  const document = new EventTarget();
  document.documentElement = { dataset: {} };
  document.readyState = "loading";
  document.querySelector = (selector) => elements[selector] || null;

  const window = { location: {}, matchMedia: () => ({ matches: true }) };
  const registered = new Map();
  const navigator = supportsNavigator
    ? { modelContext: { registerTool: (tool) => registered.set(tool.name, tool) } }
    : {};
  const context = vm.createContext({ window, document, Event, navigator, localStorage: storage, fetch: localFetch });
  const ready = once(document, "patternsearch:webmcp-ready");
  for (const script of scripts) {
    script.runInContext(context);
  }
  const deadline = setTimeout(() => assert.fail("WebMCP did not publish its ready event"), 5000);
  try {
    document.readyState = "interactive";
    document.dispatchEvent(new Event("DOMContentLoaded"));
    await ready;
  } finally {
    clearTimeout(deadline);
  }
  return { window, document, status, button, attributes, registered };
}

async function main() {
  const manifestResponse = await localFetch("/.well-known/mcp.json");
  assert.equal(manifestResponse.status, 200);
  const manifest = await manifestResponse.json();
  const names = manifest.tools.map((tool) => tool.name);
  names.push("pattern_search_ui_open_garment", "pattern_search_ui_filter_by_craft");
  names.sort();

  const scripts = await Promise.all([
    loadScript("/static/atelier-theme.js"),
    loadScript("/static/webmcp.js"),
  ]);
  const preferences = new Map();
  const storage = {
    getItem: (key) => preferences.get(key) || null,
    setItem: (key, value) => preferences.set(key, value),
  };

  const page = await mountPage(scripts, storage, true);
  const theme = page.document.documentElement.dataset;
  assert.equal(theme.theme, "dark");
  assert.equal(page.button.hidden, false);
  assert.equal(page.attributes.get("aria-pressed"), "true");
  page.button.dispatchEvent(new Event("click"));
  assert.equal(theme.theme, "light");
  assert.equal(page.attributes.get("aria-pressed"), "false");

  assert.equal(page.status.dataset.state, "registered");
  assert.deepEqual([...page.registered.keys()].sort(), names);
  const taxonomy = await page.registered.get("pattern_search_list_taxonomy").execute({ active_only: false });
  assert.equal(taxonomy.axes_returned, 12);
  assert.equal(taxonomy.tags_returned, 278);

  const fallback = await mountPage(scripts, storage, false);
  assert.equal(fallback.document.documentElement.dataset.theme, "light");
  assert.equal(fallback.attributes.get("aria-pressed"), "false");
  assert.equal(fallback.status.dataset.state, "bridge");
  const bridge = fallback.window.patternSearchWebMCP;
  assert.deepEqual(Array.from(bridge.listTools(), (tool) => tool.name).sort(), names);
  const bucket_ids = ["t1_neck_stand", "t1_sleeve_none"];
  const match = await bridge.callTool("pattern_search_filter_by_craft", { bucket_ids });
  assert.equal(match.total_calls, 0);
  assert.equal(match.matched_count, 1);
  const spu = match.top_k[0].spu;
  assert.equal(spu, "YHZ1502D6ZYW");

  await bridge.callTool("pattern_search_ui_filter_by_craft", { bucket_ids });
  const filtered = new URL(fallback.window.location.href, base);
  assert.equal(filtered.pathname, "/static/results.html");
  assert.deepEqual(filtered.searchParams.getAll("bucket"), bucket_ids);
  await bridge.callTool("pattern_search_ui_open_garment", { spu });
  assert.equal(fallback.window.location.href, "/static/garment.html?spu=YHZ1502D6ZYW");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
