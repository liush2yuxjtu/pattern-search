(() => {
  "use strict";

  const root = document.documentElement;
  const storageKey = "pattern-search.atelier-theme";
  let preference;
  try {
    preference = localStorage.getItem(storageKey);
  } catch (_) {
    // The toggle still works when the browser blocks storage.
  }
  const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
  root.dataset.theme = ["light", "dark"].includes(preference)
    ? preference
    : (systemTheme.matches ? "dark" : "light");

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector("[data-at-theme-toggle]");
    if (!toggle) return;
    const syncToggle = () => {
      const isDark = root.dataset.theme === "dark";
      toggle.setAttribute("aria-pressed", String(isDark));
      toggle.setAttribute("aria-label", isDark ? "切换浅色模式" : "切换深色模式");
      toggle.title = isDark ? "浅色模式" : "深色模式";
      toggle.textContent = "◐";
    };
    syncToggle();
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      syncToggle();
      try {
        localStorage.setItem(storageKey, root.dataset.theme);
      } catch (_) {
        // Keep the current page's theme even when persistence is unavailable.
      }
    });
  }, { once: true });

  document.addEventListener("patternsearch:webmcp-ready", () => {
    const status = document.querySelector("[data-at-webmcp]");
    if (!status) return;
    const bridge = window.patternSearchWebMCP;
    const allTools = bridge && typeof bridge.listTools === "function" ? bridge.listTools() : [];
    const serverTools = allTools.filter((tool) => !String(tool.name || "").startsWith("pattern_search_ui_"));
    const hasServerTools = serverTools.some((tool) => tool.name === "pattern_search_list_taxonomy");
    if (!hasServerTools) {
      status.dataset.state = "unavailable";
      status.textContent = "● 0";
      status.title = "Human · HTTP · WebMCP 工具不可用";
    } else if (bridge.registeredWithNavigator) {
      status.dataset.state = "registered";
      status.textContent = `● ${serverTools.length}`;
      status.title = `Human · HTTP · WebMCP 已注册 (${serverTools.length} 工具)`;
    } else {
      status.dataset.state = "bridge";
      status.textContent = `● ${serverTools.length}`;
      status.title = `Human · HTTP · WebMCP HTTP 桥接 (${serverTools.length} 工具)`;
    }
  }, { once: true });
})();
