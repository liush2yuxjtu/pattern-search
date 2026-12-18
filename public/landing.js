(() => {
  const App = window.SewProofApp;
  const FeatureTags = window.SewProofFeatureTags;
  const state = {
    uploadedBase64: null,
    uploadedName: null,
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
  const samplesBox = document.getElementById("lens-samples");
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

  function hydrateQuickPresets(presets) {
    if (!quickPresetsBox || !Array.isArray(presets) || !presets.length) return;
    const label = document.createElement("span");
    label.className = "quick-presets-label";
    label.textContent = "快捷预设";
    const nodes = [label];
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

  async function loadSamples() {
    try {
      const data = await App.fetchBootstrap();
      hydrateQuickPresets(data.quick_presets);
      FeatureTags.renderSourceBrowser(ribbon, {
        axes: data.feature_axes,
        sourcePillars: data.source_pillars || {},
        include: () => true,
        createTagForBucket: (bucket, opts) => FeatureTags.createTag(bucket, {
          ...(opts || {}),
          href: "/static/results.html?bucket=" + encodeURIComponent(bucket.bucket_id),
        }),
        browserState: state.browserState,
      });
      ribbon.classList.remove("hidden");
      samplesBox.innerHTML = "";
      const showcase = (data.samples || []).filter((s) => s.id !== "txt_biker");
      for (const s of showcase) {
        const displayLabel = App.sampleDisplayLabel(s.label);
        const card = document.createElement("button");
        card.type = "button";
        card.className = "lens-card";
        card.innerHTML = `
          ${s.thumb_url ? `<img src="${s.thumb_url}" alt="" decoding="async" />` : ""}
          <span class="lens-caption">
            <span class="lens-label">${App.escapeHtml(displayLabel)}</span>
          </span>
        `;
        card.addEventListener("click", () => {
          if (s.cached_result) {
            App.saveResult(s.cached_result);
          }
          window.location.href = `/static/results.html?sample=${encodeURIComponent(s.id)}`;
        });
        samplesBox.appendChild(card);
      }
    } catch (err) {
      App.toast(err.message || "版型入口暂不可用");
    }
  }

  loadSamples();
})();
