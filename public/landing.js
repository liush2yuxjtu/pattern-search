(() => {
  const App = window.SewProofApp;
  const FeatureTags = window.SewProofFeatureTags;
  const state = {
    uploadedBase64: null,
    uploadedName: null,
    activeTab: "lookbook",
    lookbookView: "design",
    lookbookHits: [],
    browserState: { activePillar: "statistical_jev", query: "", showZero: false },
  };

  const form = document.getElementById("search-form");
  const pill = document.getElementById("search-pill");
  const textInput = document.getElementById("query-text");
  const fileInput = document.getElementById("file-input");
  const lensBtn = document.getElementById("lens-btn");
  const chip = document.getElementById("query-chip");
  const chipImg = document.getElementById("query-chip-img");
  const chipClear = document.getElementById("query-chip-clear");
  const btnVisual = document.getElementById("btn-visual");
  const ribbon = document.getElementById("landing-ribbon");
  const lookbookSection = document.getElementById("lookbook-section");
  const lookbookGrid = document.getElementById("lookbook-grid");
  const lookbookViewSeg = document.getElementById("lookbook-view-seg");
  const landingModeSeg = document.getElementById("landing-mode-seg");
  const handoffBanner = document.getElementById("handoff-banner");
  const quickPresetsBox = document.getElementById("quick-presets");

  // Handle cross-app query params (?q=...&spu=...&from=...&bucket=...) on landing page.
  const incomingParams = new URLSearchParams(window.location.search);
  const incomingQ = (incomingParams.get("q") || "").trim();
  const incomingSpu = (incomingParams.get("spu") || "").trim();
  const incomingBuckets = incomingParams.getAll("bucket").filter(Boolean);
  const incomingNoAuto = incomingParams.get("noauto") === "1";
  if (incomingQ) textInput.value = incomingQ;
  App.renderHandoffBanner(handoffBanner, incomingParams);
  if (!incomingNoAuto && (incomingSpu || incomingQ || incomingBuckets.length)) {
    window.location.replace(`/static/results.html${window.location.search}`);
    return;
  }

  function setUploaded(dataUrl, name) {
    state.uploadedBase64 = dataUrl;
    state.uploadedName = name;
    chipImg.src = dataUrl;
    chip.classList.remove("hidden");
  }

  function clearUploaded() {
    state.uploadedBase64 = null;
    state.uploadedName = null;
    fileInput.value = "";
    chipImg.removeAttribute("src");
    chip.classList.add("hidden");
  }

  async function handleFile(file) {
    try {
      const { dataUrl, name } = await App.readImageAsDataUrl(file);
      setUploaded(dataUrl, name);
    } catch (_) {
      App.toast("请上传 JPG、PNG 或 WebP 格式的设计图");
    }
  }

  function submitToResults(track) {
    const queryText = textInput.value.trim();
    if (!queryText && !state.uploadedBase64) {
      App.toast("请先输入款式描述，或点击相机上传设计图");
      textInput.focus();
      return;
    }
    App.savePendingQuery({
      query_text: queryText || null,
      image_base64: state.uploadedBase64,
      image_name: state.uploadedName,
      track,
      features_only: false,
      top_k: 6,
    });
    const params = new URLSearchParams();
    if (queryText) params.set("q", queryText);
    if (track === "track_a_visual_gt") params.set("mode", "visual");
    window.location.href = `/static/results.html${params.toString() ? "?" + params.toString() : ""}`;
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    submitToResults("track_b_hybrid");
  });

  btnVisual.addEventListener("click", () => submitToResults("track_a_visual_gt"));
  lensBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) handleFile(e.target.files[0]);
  });
  chipClear.addEventListener("click", clearUploaded);

  ["dragenter", "dragover"].forEach((evt) => {
    pill.addEventListener(evt, (e) => {
      e.preventDefault();
      pill.classList.add("drag-over");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    pill.addEventListener(evt, (e) => {
      e.preventDefault();
      pill.classList.remove("drag-over");
    });
  });
  pill.addEventListener("drop", (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) handleFile(file);
  });
  window.addEventListener("paste", (e) => {
    const items = (e.clipboardData && e.clipboardData.items) || [];
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        handleFile(item.getAsFile());
        App.toast("已粘贴设计图");
        break;
      }
    }
  });

  function setLandingTab(tabName) {
    state.activeTab = tabName === "taxonomy" ? "taxonomy" : "lookbook";
    const isLookbook = state.activeTab === "lookbook";
    if (lookbookSection) lookbookSection.classList.toggle("hidden", !isLookbook);
    if (lookbookViewSeg) lookbookViewSeg.classList.toggle("hidden", !isLookbook);
    if (ribbon) ribbon.classList.toggle("hidden", isLookbook);
    if (landingModeSeg) {
      landingModeSeg.querySelectorAll("[data-landing-tab]").forEach((btn) => {
        const active = btn.dataset.landingTab === state.activeTab;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-selected", String(active));
      });
    }
  }

  if (landingModeSeg) {
    landingModeSeg.querySelectorAll("[data-landing-tab]").forEach((btn) => {
      btn.addEventListener("click", () => setLandingTab(btn.dataset.landingTab));
    });
  }

  if (lookbookViewSeg) {
    lookbookViewSeg.querySelectorAll("[data-look-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.lookbookView = btn.dataset.lookView || "design";
        lookbookViewSeg.querySelectorAll("[data-look-view]").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        renderLookbook();
      });
    });
  }

  function renderLookbook() {
    if (!lookbookGrid) return;
    const hits = state.lookbookHits || [];
    if (!hits.length) {
      lookbookGrid.innerHTML = '<div class="empty-state-card"><div class="empty-state-title">暂无版库样图</div></div>';
      return;
    }
    const frag = document.createDocumentFragment();
    for (const hit of hits) {
      const viewKey = state.lookbookView;
      const imgUrl =
        viewKey === "dxf"
          ? (hit.urls?.dxf_svg || hit.urls?.design)
          : viewKey === "finished"
            ? (hit.urls?.finished || hit.urls?.design)
            : (hit.urls?.design || hit.urls?.finished);
      const handoff = App.buildDownstreamHandoffUrls(hit.spu);
      const detailUrl = `/static/garment.html?spu=${encodeURIComponent(hit.spu)}`;

      const card = document.createElement("article");
      card.className = "look-card" + (viewKey === "dxf" ? " is-dxf" : viewKey === "finished" ? " is-finished" : "");
      card.tabIndex = 0;
      card.setAttribute("aria-label", `${hit.title || hit.spu} (${hit.spu})`);
      card.innerHTML = `
        <img src="${imgUrl}" alt="${App.escapeHtml(hit.title || hit.spu)}" loading="lazy" decoding="async" />
        <div class="look-overlay">
          <div>
            <div class="look-title">${App.escapeHtml(hit.title || hit.spu)}</div>
            <div class="look-spu">${App.escapeHtml(hit.spu)}</div>
          </div>
          <div class="look-actions">
            <a class="look-pill" href="${detailUrl}">详情</a>
            <a class="look-pill primary" href="${handoff.bot1}" target="_blank" rel="noopener" title="送往 Bot 1 2D 打版 (:8904)">送往 2D 打版 →</a>
          </div>
        </div>
      `;
      card.addEventListener("click", (e) => {
        if (!e.target.closest("a")) {
          window.location.href = detailUrl;
        }
      });
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.target.closest("a")) {
          window.location.href = detailUrl;
        }
      });
      frag.appendChild(card);
    }
    lookbookGrid.replaceChildren(frag);
  }

  function hydrateQuickPresets(presets) {
    if (!quickPresetsBox || !Array.isArray(presets) || !presets.length) return;
    const nodes = [];
    for (const preset of presets) {
      const a = document.createElement("a");
      a.className = "quick-preset-chip";
      a.dataset.preset = preset.id;
      a.dataset.buckets = (preset.buckets || []).join(",");
      a.title = preset.hint || preset.label;
      const query = (preset.buckets || []).map((b) => `bucket=${encodeURIComponent(b)}`).join("&");
      a.href = `/static/results.html?${query}`;
      a.innerHTML = `<span>${App.escapeHtml(preset.label)}</span>` +
        `<span class="quick-preset-count">${Number(preset.matched_count || 0)}</span>`;
      nodes.push(a);
    }
    quickPresetsBox.replaceChildren(...nodes);
  }

  async function loadCatalogAndLookbook() {
    try {
      const [boot, catalogResp] = await Promise.all([
        App.fetchBootstrap(),
        fetch("/api/search-by-feature", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ focus_features: {}, top_k: 12 }),
        }).then((r) => (r.ok ? r.json() : null)),
      ]);
      hydrateQuickPresets(boot.quick_presets);

      state.lookbookHits = (catalogResp && catalogResp.top_k) || (boot.initial_result && boot.initial_result.top_k) || [];
      renderLookbook();

      FeatureTags.renderSourceBrowser(ribbon, {
        axes: boot.feature_axes,
        sourcePillars: boot.source_pillars || {},
        include: () => true,
        createTagForBucket: (bucket, opts) => FeatureTags.createTag(bucket, {
          ...(opts || {}),
          href: "/static/results.html?bucket=" + encodeURIComponent(bucket.bucket_id),
        }),
        browserState: state.browserState,
      });
      setLandingTab(state.activeTab);
    } catch (err) {
      App.toast(err.message || "版库加载暂不可用");
    }
  }

  loadCatalogAndLookbook();
})();
