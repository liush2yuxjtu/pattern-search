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

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountExpiryBanner, { once: true });
  } else {
    mountExpiryBanner();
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
  };
})();
