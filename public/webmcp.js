/* Browser WebMCP adapter for Pattern Search (纸样搜).
 *
 * Registers Pattern Search tools with the W3C / Chrome WebMCP API (`navigator.modelContext`)
 * when supported by the browser, and also exposes `window.patternSearchWebMCP` so any browser
 * agent or script can discover and call the exact same tools over `/mcp`.
 */
(function () {
  "use strict";

  const MCP_ENDPOINT = "/mcp";
  const DISCOVERY_URL = "/.well-known/mcp.json";
  let rpcSeq = 1;

  async function mcpRpc(method, params) {
    const res = await fetch(MCP_ENDPOINT, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: rpcSeq++,
        method,
        params: params || {},
      }),
    });
    if (!res.ok) {
      throw new Error(`MCP HTTP ${res.status}`);
    }
    const data = await res.json();
    if (data.error) {
      throw new Error(data.error.message || "MCP error");
    }
    return data.result;
  }

  async function callServerMcpTool(name, args) {
    const result = await mcpRpc("tools/call", {
      name,
      arguments: args || {},
    });
    if (result && result.isError) {
      const msg = (result.structuredContent && result.structuredContent.error) || "Tool call failed";
      throw new Error(msg);
    }
    return (result && result.structuredContent) || result;
  }

  // Interactive page-level WebMCP tools so a browser agent can also drive the visible UI.
  const UI_TOOLS = [
    {
      name: "pattern_search_ui_open_garment",
      description:
        "Navigate the current Pattern Search browser tab to a garment's full comparison page (design photo, finished garment photo, upright AAMA DXF, craft facts, and CLO3D pitfalls).",
      inputSchema: {
        type: "object",
        properties: {
          spu: { type: "string", description: "Garment SPU identifier (e.g. LMZ2186G3QMY)." },
        },
        required: ["spu"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: true },
      async execute(args) {
        const spu = String((args && args.spu) || "").trim();
        if (!spu) throw new Error("Missing required parameter: spu");
        const url = `/static/garment.html?spu=${encodeURIComponent(spu)}`;
        window.location.href = url;
        return { navigated: true, spu, url };
      },
    },
    {
      name: "pattern_search_ui_filter_by_craft",
      description:
        "Filter the Pattern Search web UI by one or more taxonomy bucket_ids and navigate to the results view showing matching patterns.",
      inputSchema: {
        type: "object",
        properties: {
          bucket_ids: {
            type: "array",
            items: { type: "string" },
            description: "List of taxonomy bucket_ids (e.g. ['t1_neck_stand', 't1_sleeve_none']).",
          },
        },
        required: ["bucket_ids"],
        additionalProperties: false,
      },
      annotations: { readOnlyHint: true },
      async execute(args) {
        const ids = Array.isArray(args && args.bucket_ids)
          ? args.bucket_ids.map((x) => String(x).replace(/^bucket:/, "").trim()).filter(Boolean)
          : [];
        if (!ids.length) throw new Error("Provide at least one bucket_id");
        const query = ids.map((id) => `bucket=${encodeURIComponent(id)}`).join("&");
        const url = `/static/results.html?${query}`;
        window.location.href = url;
        return { navigated: true, bucket_ids: ids, url };
      },
    },
  ];

  const registry = {
    protocol: "webmcp",
    mcpEndpoint: MCP_ENDPOINT,
    discoveryUrl: DISCOVERY_URL,
    registeredWithNavigator: false,
    tools: [],
    listTools() {
      return this.tools.map(({ name, description, inputSchema, annotations }) => ({
        name,
        description,
        inputSchema,
        annotations,
      }));
    },
    async callTool(name, args) {
      const tool = this.tools.find((t) => t.name === name);
      if (!tool) {
        throw new Error(`Unknown WebMCP tool: ${name}`);
      }
      return await tool.execute(args || {});
    },
  };

  window.patternSearchWebMCP = registry;

  async function initWebMCP() {
    let serverTools = [];
    try {
      const listed = await mcpRpc("tools/list", {});
      serverTools = Array.isArray(listed && listed.tools) ? listed.tools : [];
    } catch (_err) {
      serverTools = [];
    }

    const wrappedServerTools = serverTools.map((def) => ({
      name: def.name,
      description: def.description,
      inputSchema: def.inputSchema,
      annotations: def.annotations || { readOnlyHint: true },
      async execute(args) {
        return await callServerMcpTool(def.name, args || {});
      },
    }));

    const allTools = [...wrappedServerTools, ...UI_TOOLS];
    registry.tools = allTools;

    const mc = typeof navigator !== "undefined" ? navigator.modelContext : null;
    if (!mc) return;

    try {
      if (typeof mc.registerTool === "function") {
        for (const tool of allTools) {
          mc.registerTool({
            name: tool.name,
            description: tool.description,
            inputSchema: tool.inputSchema,
            annotations: tool.annotations,
            execute: tool.execute,
          });
        }
        registry.registeredWithNavigator = true;
      } else if (typeof mc.provideContext === "function") {
        mc.provideContext({
          tools: allTools.map((tool) => ({
            name: tool.name,
            description: tool.description,
            inputSchema: tool.inputSchema,
            annotations: tool.annotations,
            execute: tool.execute,
          })),
        });
        registry.registeredWithNavigator = true;
      }
    } catch (_err) {
      registry.registeredWithNavigator = false;
    }
  }

  function startWebMCP() {
    return initWebMCP().finally(() => document.dispatchEvent(new Event("patternsearch:webmcp-ready")));
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startWebMCP, { once: true });
  } else {
    startWebMCP();
  }
})();
