window.SewProofApp = (() => {
  const STORAGE_RESULT = "sewproof.lastResult.v8";
  const STORAGE_QUERY = "sewproof.pendingQuery.v3";

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function saveResult(res, baseResult = null) {
    try {
      sessionStorage.setItem(STORAGE_RESULT, JSON.stringify({ result: res, baseResult }));
    } catch (_) {}
  }

  function loadSearchState() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORAGE_RESULT));
      if (saved?.result) return saved;
      return { result: saved, baseResult: null };
    } catch (_) {
      return { result: null, baseResult: null };
    }
  }

  function loadResult() {
    return loadSearchState().result;
  }

  function savePendingQuery(q) {
    try {
      sessionStorage.setItem(STORAGE_QUERY, JSON.stringify(q));
    } catch (_) {}
  }

  function popPendingQuery() {
    try {
      const raw = sessionStorage.getItem(STORAGE_QUERY);
      sessionStorage.removeItem(STORAGE_QUERY);
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  let _toastTimer = null;
  function toast(msg) {
    const node = document.getElementById("toast");
    if (!node) return;
    node.textContent = msg;
    node.classList.remove("hidden");
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => node.classList.add("hidden"), 2500);
  }

  async function fetchBootstrap() {
    const resp = await fetch("/api/bootstrap");
    if (!resp.ok) throw new Error("页面加载失败");
    return resp.json();
  }

  async function runLiveSearch(payload) {
    const resp = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error("检索暂时不可用，请稍后重试");
    saveResult(data);
    return data;
  }

  async function downloadBrief(result) {
    if (!result) return;
    const resp = await fetch("/api/handoff", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ result, format: "md" }),
    });
    if (!resp.ok) throw new Error("导出试版单失败");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "试版参考单.md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function readImageAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      if (!file || !file.type.startsWith("image/")) {
        reject(new Error("请上传 JPG、PNG 或 WebP 格式图片"));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const rawUrl = reader.result;
        const img = new Image();
        img.onload = () => {
          const maxDim = 960;
          const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
          const w = Math.max(1, Math.round(img.width * scale));
          const h = Math.max(1, Math.round(img.height * scale));
          try {
            const canvas = document.createElement("canvas");
            canvas.width = w;
            canvas.height = h;
            const ctx = canvas.getContext("2d");
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, w, h);
            ctx.drawImage(img, 0, 0, w, h);
            const compactUrl = canvas.toDataURL("image/jpeg", 0.88);
            const baseName = (file.name || "design").replace(/\.[^.]+$/, "") + ".jpg";
            resolve({ dataUrl: compactUrl, name: baseName });
          } catch (_) {
            resolve({ dataUrl: rawUrl, name: file.name || "design.jpg" });
          }
        };
        img.onerror = () => resolve({ dataUrl: rawUrl, name: file.name || "design.jpg" });
        img.src = rawUrl;
      };
      reader.onerror = () => reject(new Error("图片读取失败"));
      reader.readAsDataURL(file);
    });
  }

  function sampleDisplayLabel(label) {
    return String(label || "").replace(/\(负例\)|（负例）/g, "").trim() || "示例款";
  }

  function factoryViews(hit) {
    return [
      { key: "design", label: "设计图", url: hit.urls.design, contain: false },
      { key: "finished", label: "车胚实拍", url: hit.urls.finished, contain: true },
      { key: "dxf", label: "DXF 纸样", url: hit.urls.dxf_svg, contain: true },
    ].filter((view) => view.url);
  }

  /**
   * 方案 A: Mobbin Continuous Filmstrip Glide.
   * Damped lerp horizontal scroll driven by mouse glide (zero clicks),
   * plus trackpad/wheel, keyboard arrows, and dot-click fallback.
   */
  function mountFilmstripGlide(containerEl, views, options) {
    const opts = options || {};
    const list = (views || []).filter((v) => v && v.url);
    if (!list.length) {
      containerEl.innerHTML = "";
      return null;
    }

    const defaultIndex = Math.max(0, Math.min(list.length - 1, opts.initialIndex || 0));
    const widthRatio = opts.slideWidthRatio || 0.72;
    const gap = opts.gap || 14;
    let activeIdx = defaultIndex;
    let currentX = 0;
    let targetX = 0;
    let rafId = null;

    containerEl.classList.add("film-host");
    containerEl.innerHTML = "";

    const track = document.createElement("div");
    track.className = "film-track";

    const slides = list.map((v, i) => {
      const slide = document.createElement("div");
      slide.className = "film-slide" + (v.contain ? " contain" : "") + (i === defaultIndex ? " center" : "");
      if (v.key) slide.dataset.view = v.key;
      slide.innerHTML = `<img src="${v.url}" alt="${escapeHtml(v.label || "")}" decoding="async" />` +
        (v.label ? `<span class="film-cap">${escapeHtml(v.label)}</span>` : "");
      track.appendChild(slide);
      return slide;
    });
    containerEl.appendChild(track);

    let dots = [];
    if (list.length > 1) {
      const dotsWrap = document.createElement("div");
      dotsWrap.className = "film-dots";
      dots = list.map((v, i) => {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.className = "film-dot" + (i === defaultIndex ? " active" : "");
        dot.title = v.label || "";
        dot.setAttribute("aria-label", v.label || `视图 ${i + 1}`);
        dot.addEventListener("mouseenter", (e) => {
          e.stopPropagation();
          glideToIndex(i);
        });
        dot.addEventListener("click", (e) => {
          e.stopPropagation();
          glideToIndex(i);
        });
        dotsWrap.appendChild(dot);
        return dot;
      });
      containerEl.appendChild(dotsWrap);
    }

    let slideW = 240;
    let sidePad = 40;

    function measureAndLayout(snap) {
      const w = containerEl.clientWidth || 340;
      slideW = Math.round(w * widthRatio);
      sidePad = Math.max(0, Math.round((w - slideW) / 2));
      track.style.paddingLeft = `${sidePad}px`;
      track.style.paddingRight = `${sidePad}px`;
      track.style.gap = `${gap}px`;
      slides.forEach((s) => { s.style.width = `${slideW}px`; });
      const desired = indexToOffset(activeIdx);
      targetX = desired;
      if (snap) {
        currentX = desired;
        applyTransform();
      } else {
        startAnim();
      }
    }

    function maxOffset() {
      return Math.max(0, (list.length - 1) * (slideW + gap));
    }

    function indexToOffset(idx) {
      return Math.max(0, Math.min(maxOffset(), idx * (slideW + gap)));
    }

    function applyTransform() {
      track.style.transform = `translate3d(${-currentX.toFixed(2)}px, 0, 0)`;
      const step = Math.max(1, slideW + gap);
      const nearest = Math.max(0, Math.min(list.length - 1, Math.round(currentX / step)));
      if (nearest !== activeIdx) {
        slides[activeIdx].classList.remove("center");
        if (dots[activeIdx]) dots[activeIdx].classList.remove("active");
        activeIdx = nearest;
        slides[activeIdx].classList.add("center");
        if (dots[activeIdx]) dots[activeIdx].classList.add("active");
      }
    }

    function tick() {
      if (document.hidden) {
        rafId = null;
        return;
      }
      currentX += (targetX - currentX) * 0.14;
      applyTransform();
      if (Math.abs(targetX - currentX) > 0.35) {
        rafId = requestAnimationFrame(tick);
      } else {
        currentX = targetX;
        applyTransform();
        rafId = null;
      }
    }

    function startAnim() {
      if (!rafId) rafId = requestAnimationFrame(tick);
    }

    function glideToIndex(idx) {
      const clamped = Math.max(0, Math.min(list.length - 1, idx));
      targetX = indexToOffset(clamped);
      startAnim();
    }

    measureAndLayout(true);
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(() => measureAndLayout(true));
      ro.observe(containerEl);
    }

    if (list.length > 1) {
      containerEl.addEventListener("mousemove", (e) => {
        const rect = containerEl.getBoundingClientRect();
        if (!rect.width) return;
        const margin = Math.min(36, rect.width * 0.1);
        const t = Math.max(0, Math.min(1, (e.clientX - rect.left - margin) / Math.max(1, rect.width - margin * 2)));
        targetX = t * maxOffset();
        startAnim();
      });

      if (opts.wheel) {
        containerEl.addEventListener("wheel", (e) => {
          const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
          if (!delta) return;
          e.preventDefault();
          targetX = Math.max(0, Math.min(maxOffset(), targetX + delta * 0.85));
          startAnim();
        }, { passive: false });
      }

      if (opts.resetOnLeave) {
        containerEl.addEventListener("mouseleave", () => glideToIndex(defaultIndex));
      }

      if (opts.keyboard) {
        window.addEventListener("keydown", (e) => {
          if (e.key === "ArrowRight") glideToIndex(activeIdx + 1);
          else if (e.key === "ArrowLeft") glideToIndex(activeIdx - 1);
        });
      }
    }

    return { glideToIndex };
  }

  function formatExpiryTimestamp(isoStr) {
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return isoStr;
    const pad = (n) => String(n).padStart(2, "0");
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  }

  function formatRemainingZh(sec) {
    if (sec <= 0) return "已到期";
    const totalMin = Math.ceil(sec / 60);
    const hours = Math.floor(totalMin / 60);
    const mins = totalMin % 60;
    if (hours > 0 && mins > 0) return `剩余 ${hours} 小时 ${mins} 分钟`;
    if (hours > 0) return `剩余 ${hours} 小时`;
    return `剩余 ${mins} 分钟`;
  }

  async function mountExpiryBanner() {
    if (document.getElementById("temp-expiry-banner")) return;
    try {
      const resp = await fetch("/api/status", { cache: "no-store" });
      if (!resp.ok) return;
      const info = await resp.json();
      if (!info || !info.temporary || !info.expires_at) return;

      const expiresMs = typeof info.expires_epoch === "number"
        ? info.expires_epoch * 1000
        : Date.parse(info.expires_at);
      if (Number.isNaN(expiresMs)) return;

      const formattedTime = formatExpiryTimestamp(info.expires_at);
      const banner = document.createElement("div");
      banner.id = "temp-expiry-banner";
      banner.className = "temp-expiry-banner";
      banner.setAttribute("role", "status");

      const dot = document.createElement("span");
      dot.className = "temp-expiry-dot";
      dot.setAttribute("aria-hidden", "true");

      const text = document.createElement("span");
      text.className = "temp-expiry-text";

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "temp-expiry-close";
      closeBtn.setAttribute("aria-label", "暂时隐藏提示");
      closeBtn.textContent = "×";

      banner.append(dot, text, closeBtn);
      document.body.prepend(banner);

      const notePrefix = info.banner_note ? `${escapeHtml(info.banner_note)} · ` : "";

      function updateText() {
        const remSec = Math.floor((expiresMs - Date.now()) / 1000);
        if (remSec <= 0) {
          banner.classList.add("is-expired");
          text.innerHTML = `${notePrefix}局域网临时预览已于 <strong>${escapeHtml(formattedTime)}</strong> 失效`;
          return false;
        }
        banner.classList.remove("is-expired");
        text.innerHTML = `${notePrefix}局域网临时预览 · 将于 <strong>${escapeHtml(formattedTime)}</strong> 自动失效（${escapeHtml(formatRemainingZh(remSec))}）`;
        return true;
      }

      updateText();
      const timerId = window.setInterval(() => {
        if (document.hidden || !banner.isConnected) return;
        if (!updateText()) window.clearInterval(timerId);
      }, 30000);

      document.addEventListener("visibilitychange", () => {
        if (!document.hidden && banner.isConnected) updateText();
      });

      closeBtn.addEventListener("click", () => {
        window.clearInterval(timerId);
        banner.remove();
      });
    } catch (_) {}
  }

  const HANDOFF_SOURCES = {
    "atelier-gate": "01 Atelier Gate",
    "hub": "00 Hub",
    "et2clo": "03 ET2CLO",
    "design2clo-pattern": "04 Design2CLO Pattern",
    "clo-pattern2garment": "05 CLO Pattern2Garment",
    "design2clo-garment": "06 Design2CLO Garment",
    "pattern-search": "02 Pattern Search",
  };

  function buildDownstreamHandoffUrls(spu) {
    const encoded = encodeURIComponent(String(spu || "").trim());
    return {
      bot1: `http://127.0.0.1:8904/?spu=${encoded}&from=pattern-search`,
      orchestrator: `http://127.0.0.1:8906/?spu=${encoded}&from=pattern-search`,
    };
  }

  function buildMcpCallSnippet(toolName, args) {
    return JSON.stringify(
      {
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: {
          name: toolName,
          arguments: args || {},
        },
      },
      null,
      2
    );
  }

  async function copyText(text, successMsg) {
    const value = String(text || "");
    if (!value) return false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(value);
      } else {
        const ta = document.createElement("textarea");
        ta.value = value;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      if (successMsg) toast(successMsg);
      return true;
    } catch (_) {
      toast("复制失败，请手动复制");
      return false;
    }
  }

  function renderHandoffBanner(containerEl, params) {
    if (!containerEl || !params) return;
    const fromRaw = (params.get("from") || "").trim();
    const qVal = (params.get("q") || "").trim();
    const spuVal = (params.get("spu") || "").trim();
    if (!fromRaw && !spuVal) {
      containerEl.classList.add("hidden");
      containerEl.innerHTML = "";
      return;
    }
    const sourceLabel = HANDOFF_SOURCES[fromRaw] || fromRaw || "外部应用";
    const parts = [];
    if (fromRaw) parts.push(`来自 <strong>${escapeHtml(sourceLabel)}</strong> 的跨应用交接`);
    if (spuVal) parts.push(`款号 <code>${escapeHtml(spuVal)}</code>`);
    if (qVal) parts.push(`检索词「${escapeHtml(qVal)}」`);
    containerEl.innerHTML = `
      <span class="handoff-banner-dot" aria-hidden="true"></span>
      <span class="handoff-banner-text">${parts.join(" · ")}</span>
      <button type="button" class="handoff-banner-close" aria-label="关闭交接提示">×</button>
    `;
    const closeBtn = containerEl.querySelector(".handoff-banner-close");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => containerEl.classList.add("hidden"));
    }
    containerEl.classList.remove("hidden");
  }

  function mountMcpInspector() {
    const drawer = document.getElementById("at-mcp-drawer");
    const toggleBtn = document.querySelector("[data-at-mcp-toggle]");
    const statusPill = document.querySelector("[data-at-webmcp]");
    if (!drawer || !toggleBtn) return;

    const SAMPLE_ARGS = {
      pattern_search_list_taxonomy: { axis_id: "t1_neckline", active_only: true },
      pattern_search_filter_by_craft: { bucket_ids: ["t1_neck_stand", "t1_sleeve_none"], top_k: 6 },
      pattern_search_by_reference: { spu: "YHZ1502D6ZYW", top_k: 3, exclude_self: true },
      pattern_search_get_garment: { spu: "YHZ1502D6ZYW" },
      pattern_search_get_dxf_preview: { spu: "YHZ1502D6ZYW", include_svg: false },
      pattern_search_export_brief: { spus: ["YHZ1502D6ZYW"], format: "md" },
    };

    let rpcSeq = 100;
    let lastOutputText = "";

    drawer.innerHTML = `
      <div class="at-mcp-inner">
        <div class="at-mcp-head">
          <div class="at-mcp-title-wrap">
            <h2 class="at-mcp-title">MCP &amp; WebMCP 实时检查器</h2>
            <span class="at-mcp-endpoints">
              <code>POST /mcp</code> · <a href="/.well-known/mcp.json" target="_blank" rel="noopener">/.well-known/mcp.json</a> · <a href="/health" target="_blank" rel="noopener">/health</a>
            </span>
          </div>
          <button type="button" class="at-mcp-close" data-mcp-close aria-label="关闭检查器">×</button>
        </div>

        <div class="at-mcp-status-row" data-mcp-status-row>
          <span class="at-mcp-badge" data-mcp-nav-status>检测 navigator.modelContext 中…</span>
          <span class="at-mcp-meta" data-mcp-tool-count>工具加载中…</span>
        </div>

        <div class="at-mcp-grid">
          <div class="at-mcp-col">
            <div class="at-mcp-section-title">已注册 WebMCP / MCP 工具</div>
            <div class="at-mcp-tool-list" data-mcp-tool-list></div>
          </div>

          <div class="at-mcp-col">
            <div class="at-mcp-section-title">一键实时调用 /mcp</div>
            <div class="at-mcp-quick-actions">
              <button type="button" class="at-mcp-btn primary" data-mcp-action="tools_list">运行 tools/list</button>
              <button type="button" class="at-mcp-btn" data-mcp-action="sample_taxonomy">试跑 list_taxonomy</button>
              <button type="button" class="at-mcp-btn" data-mcp-action="sample_craft">试跑 filter_by_craft</button>
              <button type="button" class="at-mcp-btn" data-mcp-action="sample_garment">试跑 get_garment</button>
              <button type="button" class="at-mcp-btn" data-mcp-action="check_health">检查 /health</button>
            </div>

            <div class="at-mcp-runner">
              <div class="at-mcp-runner-row">
                <select class="at-mcp-select" data-mcp-tool-select aria-label="选择 MCP 工具"></select>
                <button type="button" class="at-mcp-btn primary" data-mcp-run-call>执行 tools/call</button>
                <button type="button" class="at-mcp-btn" data-mcp-copy-curl>复制 curl</button>
              </div>
              <textarea class="at-mcp-args" data-mcp-args rows="3" spellcheck="false" aria-label="工具参数 JSON"></textarea>
            </div>

            <div class="at-mcp-output-head">
              <span class="at-mcp-output-meta" data-mcp-output-meta>点击上方按钮实时测试 /mcp 或 /health</span>
              <button type="button" class="at-mcp-btn small" data-mcp-copy-output>复制响应</button>
            </div>
            <pre class="at-mcp-output" data-mcp-output>等待执行…</pre>
          </div>
        </div>
      </div>
    `;

    const navStatusEl = drawer.querySelector("[data-mcp-nav-status]");
    const toolCountEl = drawer.querySelector("[data-mcp-tool-count]");
    const toolListEl = drawer.querySelector("[data-mcp-tool-list]");
    const selectEl = drawer.querySelector("[data-mcp-tool-select]");
    const argsEl = drawer.querySelector("[data-mcp-args]");
    const outputMetaEl = drawer.querySelector("[data-mcp-output-meta]");
    const outputEl = drawer.querySelector("[data-mcp-output]");

    function getCurrentSpu() {
      const fromUrl = new URLSearchParams(window.location.search).get("spu");
      if (fromUrl) return fromUrl.trim();
      const saved = loadResult();
      const topSpu = saved && saved.top_k && saved.top_k[0] && saved.top_k[0].spu;
      return topSpu || "YHZ1502D6ZYW";
    }

    function sampleArgsFor(toolName) {
      const spu = getCurrentSpu();
      if (toolName === "pattern_search_get_garment") return { spu };
      if (toolName === "pattern_search_get_dxf_preview") return { spu, include_svg: false };
      if (toolName === "pattern_search_by_reference") return { spu, top_k: 3, exclude_self: true };
      if (toolName === "pattern_search_export_brief") return { spus: [spu], format: "md" };
      return SAMPLE_ARGS[toolName] || {};
    }

    function renderToolRegistry() {
      const bridge = window.patternSearchWebMCP;
      const tools = bridge && typeof bridge.listTools === "function" ? bridge.listTools() : [];
      const hasNative = Boolean(typeof navigator !== "undefined" && navigator.modelContext);
      if (bridge && bridge.registeredWithNavigator) {
        navStatusEl.dataset.state = "registered";
        navStatusEl.textContent = "navigator.modelContext · 已原生注册";
      } else if (tools.length > 0) {
        navStatusEl.dataset.state = "bridge";
        navStatusEl.textContent = hasNative ? "WebMCP · HTTP 桥接（回退）" : "navigator.modelContext 未启用 · HTTP 桥接就绪";
      } else {
        navStatusEl.dataset.state = "unavailable";
        navStatusEl.textContent = "WebMCP · 暂未发现工具";
      }

      const uiCount = tools.filter((t) => t.name.startsWith("pattern_search_ui_")).length;
      const serverCount = tools.length - uiCount;
      toolCountEl.textContent = `已注册 ${tools.length} 个工具（服务端 ${serverCount} · 页面 UI ${uiCount}）`;

      toolListEl.innerHTML = "";
      const serverTools = tools.filter((t) => !t.name.startsWith("pattern_search_ui_"));
      for (const tool of tools) {
        const isUi = tool.name.startsWith("pattern_search_ui_");
        const row = document.createElement("div");
        row.className = "at-mcp-tool-item";
        row.innerHTML = `
          <div class="at-mcp-tool-top">
            <code class="at-mcp-tool-name">${escapeHtml(tool.name)}</code>
            <span class="at-mcp-tool-kind ${isUi ? "is-ui" : "is-server"}">${isUi ? "Page WebMCP" : "Server MCP"}</span>
          </div>
          <p class="at-mcp-tool-desc">${escapeHtml(tool.description || "")}</p>
        `;
        if (!isUi) {
          const fillBtn = document.createElement("button");
          fillBtn.type = "button";
          fillBtn.className = "at-mcp-btn small";
          fillBtn.textContent = "填入参数";
          fillBtn.addEventListener("click", () => {
            selectEl.value = tool.name;
            argsEl.value = JSON.stringify(sampleArgsFor(tool.name), null, 2);
            toast(`已加载 ${tool.name} 示例参数`);
          });
          row.querySelector(".at-mcp-tool-top").appendChild(fillBtn);
        }
        toolListEl.appendChild(row);
      }

      const prevSelected = selectEl.value;
      selectEl.innerHTML = "";
      const optionsSource = serverTools.length ? serverTools : Object.keys(SAMPLE_ARGS).map((name) => ({ name }));
      for (const tool of optionsSource) {
        const opt = document.createElement("option");
        opt.value = tool.name;
        opt.textContent = tool.name;
        selectEl.appendChild(opt);
      }
      if (prevSelected && optionsSource.some((t) => t.name === prevSelected)) {
        selectEl.value = prevSelected;
      } else if (optionsSource.length) {
        selectEl.value = optionsSource[0].name;
      }
      if (!argsEl.value.trim()) {
        argsEl.value = JSON.stringify(sampleArgsFor(selectEl.value), null, 2);
      }
    }

    async function runRpc(method, params) {
      const started = performance.now();
      outputMetaEl.textContent = `正在请求 POST /mcp (${method})…`;
      outputEl.textContent = "请求中…";
      try {
        const resp = await fetch("/mcp", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json, text/event-stream",
          },
          body: JSON.stringify({
            jsonrpc: "2.0",
            id: ++rpcSeq,
            method,
            params: params || {},
          }),
        });
        const elapsedMs = Math.round(performance.now() - started);
        const data = await resp.json();
        const proto = resp.headers.get("MCP-Protocol-Version") || "";
        const sid = resp.headers.get("Mcp-Session-Id") || "";
        lastOutputText = JSON.stringify(data, null, 2);
        outputEl.textContent = lastOutputText;
        outputMetaEl.textContent = `HTTP ${resp.status} · ${elapsedMs} ms${proto ? ` · ${proto}` : ""}${sid ? ` · session ${sid.slice(0, 8)}` : ""}`;
      } catch (err) {
        lastOutputText = String((err && err.message) || err);
        outputEl.textContent = lastOutputText;
        outputMetaEl.textContent = "请求失败";
      }
    }

    async function runHealthCheck() {
      const started = performance.now();
      outputMetaEl.textContent = "正在请求 GET /health…";
      outputEl.textContent = "请求中…";
      try {
        const resp = await fetch("/health", { cache: "no-store" });
        const elapsedMs = Math.round(performance.now() - started);
        const data = await resp.json();
        lastOutputText = JSON.stringify(data, null, 2);
        outputEl.textContent = lastOutputText;
        outputMetaEl.textContent = `HTTP ${resp.status} · ${elapsedMs} ms · GET /health`;
      } catch (err) {
        lastOutputText = String((err && err.message) || err);
        outputEl.textContent = lastOutputText;
        outputMetaEl.textContent = "健康检查失败";
      }
    }

    function setOpen(open) {
      drawer.hidden = !open;
      toggleBtn.setAttribute("aria-expanded", String(open));
      if (open) {
        renderToolRegistry();
      }
    }

    toggleBtn.addEventListener("click", () => setOpen(drawer.hidden));
    if (statusPill) {
      statusPill.style.cursor = "pointer";
      statusPill.title = "点击打开 MCP & WebMCP 实时检查器";
      statusPill.addEventListener("click", () => setOpen(drawer.hidden));
    }
    drawer.querySelector("[data-mcp-close]").addEventListener("click", () => {
      setOpen(false);
      toggleBtn.focus();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !drawer.hidden) {
        setOpen(false);
        toggleBtn.focus();
      }
    });

    selectEl.addEventListener("change", () => {
      argsEl.value = JSON.stringify(sampleArgsFor(selectEl.value), null, 2);
    });

    drawer.querySelector("[data-mcp-action='tools_list']").addEventListener("click", () => {
      runRpc("tools/list", {});
    });
    drawer.querySelector("[data-mcp-action='sample_taxonomy']").addEventListener("click", () => {
      const args = sampleArgsFor("pattern_search_list_taxonomy");
      selectEl.value = "pattern_search_list_taxonomy";
      argsEl.value = JSON.stringify(args, null, 2);
      runRpc("tools/call", { name: "pattern_search_list_taxonomy", arguments: args });
    });
    drawer.querySelector("[data-mcp-action='sample_craft']").addEventListener("click", () => {
      const args = sampleArgsFor("pattern_search_filter_by_craft");
      selectEl.value = "pattern_search_filter_by_craft";
      argsEl.value = JSON.stringify(args, null, 2);
      runRpc("tools/call", { name: "pattern_search_filter_by_craft", arguments: args });
    });
    drawer.querySelector("[data-mcp-action='sample_garment']").addEventListener("click", () => {
      const args = sampleArgsFor("pattern_search_get_garment");
      selectEl.value = "pattern_search_get_garment";
      argsEl.value = JSON.stringify(args, null, 2);
      runRpc("tools/call", { name: "pattern_search_get_garment", arguments: args });
    });
    drawer.querySelector("[data-mcp-action='check_health']").addEventListener("click", runHealthCheck);

    drawer.querySelector("[data-mcp-run-call]").addEventListener("click", () => {
      const toolName = selectEl.value;
      let parsedArgs = {};
      try {
        parsedArgs = argsEl.value.trim() ? JSON.parse(argsEl.value) : {};
      } catch (_) {
        toast("参数 JSON 格式有误，请检查后再运行");
        return;
      }
      runRpc("tools/call", { name: toolName, arguments: parsedArgs });
    });

    drawer.querySelector("[data-mcp-copy-curl]").addEventListener("click", () => {
      const toolName = selectEl.value;
      let parsedArgs = {};
      try {
        parsedArgs = argsEl.value.trim() ? JSON.parse(argsEl.value) : {};
      } catch (_) {
        toast("参数 JSON 格式有误，无法生成 curl");
        return;
      }
      const payload = JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: { name: toolName, arguments: parsedArgs },
      });
      const cmd = `curl -sS -X POST ${window.location.origin}/mcp -H 'Content-Type: application/json' -d '${payload.replace(/'/g, "'\\''")}'`;
      copyText(cmd, "已复制 MCP curl 命令");
    });

    drawer.querySelector("[data-mcp-copy-output]").addEventListener("click", () => {
      if (!lastOutputText) {
        toast("暂无响应可复制");
        return;
      }
      copyText(lastOutputText, "已复制 MCP 响应 JSON");
    });

    document.addEventListener("patternsearch:webmcp-ready", renderToolRegistry);
    renderToolRegistry();
  }

  function bootSharedWidgets() {
    mountExpiryBanner();
    mountMcpInspector();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootSharedWidgets, { once: true });
  } else {
    bootSharedWidgets();
  }

  return {
    escapeHtml,
    saveResult,
    loadResult,
    loadSearchState,
    savePendingQuery,
    popPendingQuery,
    toast,
    fetchBootstrap,
    runLiveSearch,
    downloadBrief,
    readImageAsDataUrl,
    sampleDisplayLabel,
    factoryViews,
    mountFilmstripGlide,
    buildDownstreamHandoffUrls,
    buildMcpCallSnippet,
    copyText,
    renderHandoffBanner,
  };
})();
