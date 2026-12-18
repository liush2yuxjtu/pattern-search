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
    const syncToggle = () => toggle.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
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
    const bridge = window.patternSearchWebMCP;
    const hasServerTools = bridge.listTools().some((tool) => tool.name === "pattern_search_list_taxonomy");
    if (!hasServerTools) {
      status.dataset.state = "unavailable";
      status.textContent = "WebMCP · 工具不可用";
    } else if (bridge.registeredWithNavigator) {
      status.dataset.state = "registered";
      status.textContent = "WebMCP · 已注册";
    } else {
      status.dataset.state = "bridge";
      status.textContent = "WebMCP · HTTP 桥接";
    }
  }, { once: true });
})();
