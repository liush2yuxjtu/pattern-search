(() => {
  const App = window.SewProofApp;

  const comparisonEl = document.getElementById("detail-comparison");
  const infoGrid = document.getElementById("detail-grid");
  const spuEl = document.getElementById("detail-spu");
  const subEl = document.getElementById("detail-sub");
  const downloadsEl = document.getElementById("detail-downloads");
  const deltasWrap = document.getElementById("detail-deltas-wrap");
  const deltasEl = document.getElementById("detail-deltas");
  const expertWrap = document.getElementById("detail-expert-wrap");
  const expertQuantEl = document.getElementById("detail-expert-quant");
  const expertEl = document.getElementById("detail-expert");
  const risksWrap = document.getElementById("detail-risks-wrap");
  const risksEl = document.getElementById("detail-risks");
  const piecesWrap = document.getElementById("detail-pieces-wrap");
  const piecesEl = document.getElementById("detail-pieces");
  const relatedSec = document.getElementById("related-section");
  const relatedGrid = document.getElementById("related-grid");
  const findSimilarBtn = document.getElementById("find-similar-btn");

  const FEATURE_NAME_ZH = {
    garment_category: "品类",
    fit_silhouette: "合体度",
    neckline_family: "领型",
    sleeve_length: "袖长",
    garment_length: "衣长",
  };

  function renderHit(hit, allHits) {
    const title = hit.title || hit.spu;
    document.title = `${title} · 纸样搜`;
    spuEl.textContent = title;
    subEl.textContent = [
      title === hit.spu ? "" : hit.spu,
      ...(hit.tags || []),
      hit.size_code ? `${hit.size_code} 码` : "",
    ].filter(Boolean).join(" · ");

    for (const view of App.factoryViews(hit)) {
      const link = document.createElement("a");
      link.className = "detail-visual";
      link.dataset.view = view.key;
      link.href = view.url;
      link.target = "_blank";
      link.rel = "noopener";
      const img = document.createElement("img");
      img.src = view.url;
      img.alt = view.label;
      const caption = document.createElement("span");
      caption.textContent = view.label;
      link.append(img, caption);
      comparisonEl.appendChild(link);
    }

    infoGrid.classList.remove("hidden");
    const downloadUrl = hit.urls.dl_factory_dxf;
    if (downloadUrl) {
      const download = document.createElement("a");
      download.className = "dl-card-btn primary";
      download.href = downloadUrl;
      download.textContent = "下载工厂 DXF";
      download.setAttribute("download", "");
      downloadsEl.replaceChildren(download);
    } else {
      downloadsEl.textContent = "暂无工厂 DXF";
    }

    const fc = hit.feature_comparison;
    deltasEl.innerHTML = "";
    if (fc && (fc.adaptation_deltas || []).length) {
      deltasWrap.classList.remove("hidden");
      for (const d of fc.adaptation_deltas) {
        const span = document.createElement("span");
        span.className = "delta-pill";
        const label = FEATURE_NAME_ZH[d.feature] || "";
        span.textContent = `${label ? label + "：" : ""}${d.candidate} → ${d.expected}`;
        deltasEl.appendChild(span);
      }
    } else if (fc) {
      deltasWrap.classList.remove("hidden");
      const span = document.createElement("span");
      span.className = "delta-pill ok";
      span.textContent = "核心结构一致，可直接按图制版";
      deltasEl.appendChild(span);
    }

    const expert = hit.expert_facts;
    if (expertEl) expertEl.innerHTML = "";
    if (expert && expertWrap && expertEl && ((expert.tag_pills || []).length || Object.keys(expert.quant_summary || {}).length)) {
      expertWrap.classList.remove("hidden");
      const q = expert.quant_summary || {};
      const qParts = [];
      if (typeof q.bust_cm === "number") qParts.push(`成衣胸围 ${q.bust_cm.toFixed(1)} cm`);
      if (typeof q.bust_ease_vs_m_cm === "number") {
        qParts.push(`M码净体松量 ${q.bust_ease_vs_m_cm >= 0 ? "+" : ""}${q.bust_ease_vs_m_cm.toFixed(1)} cm`);
      }
      if (typeof q.body_length_cm === "number") qParts.push(`衣长 ${q.body_length_cm.toFixed(1)} cm`);
      if (q.silhouette) qParts.push(`廓形 ${q.silhouette}`);
      if (q.fabric_stretch_hint) qParts.push(q.fabric_stretch_hint);
      if (expertQuantEl) {
        if (qParts.length) {
          expertQuantEl.textContent = qParts.join(" · ");
          expertQuantEl.classList.remove("hidden");
        } else {
          expertQuantEl.classList.add("hidden");
        }
      }
      const evRank = { archive_measure: 0, archive_fabric: 1, dxf_piece: 2, visual_and_catalog: 3, dxf_or_visual: 4 };
      const sortedPills = [...(expert.tag_pills || [])].sort(
        (a, b) => (evRank[a.evidence_type] ?? 9) - (evRank[b.evidence_type] ?? 9),
      );
      for (const pill of sortedPills.slice(0, 16)) {
        const span = document.createElement("span");
        span.className = "expert-pill";
        const codeHtml = pill.v1_code ? `<span class="tag-code">${App.escapeHtml(pill.v1_code)}</span>` : "";
        span.innerHTML = `${codeHtml}${App.escapeHtml(pill.short_label_zh)}`;
        span.title = `[${pill.source_label_zh || "专家规范"}] ${pill.axis_label_zh || ""} · ${pill.full_label_zh || pill.short_label_zh}`;
        expertEl.appendChild(span);
      }
    } else if (expertWrap) {
      expertWrap.classList.add("hidden");
    }

    const risks = hit.clo3d_risks || [];
    risksEl.innerHTML = "";
    if (risks.length) {
      risksWrap.classList.remove("hidden");
      for (const r of risks) {
        const span = document.createElement("span");
        span.className = "risk-pill";
        span.textContent = `${r.short_label_zh}` + (r.rule_count ? ` · ${r.rule_count}条` : "");
        if (r.top_anti_mistake_cn || r.top_rule_title_cn) {
          span.title = [r.full_label_zh, r.top_rule_title_cn, r.top_anti_mistake_cn].filter(Boolean).join("\n");
        }
        risksEl.appendChild(span);
      }
    } else {
      risksWrap.classList.add("hidden");
    }

    const blocks = (hit.strict_gt && hit.strict_gt.block_names) || [];
    piecesEl.innerHTML = "";
    if (blocks.length) {
      piecesWrap.classList.remove("hidden");
      for (const b of blocks) {
        const span = document.createElement("span");
        span.className = "piece-pill";
        span.textContent = b.replace(`${hit.spu}.`, "");
        piecesEl.appendChild(span);
      }
    }

    findSimilarBtn.classList.remove("hidden");
    findSimilarBtn.onclick = () => {
      App.savePendingQuery({
        query_spu: hit.spu,
        track: "track_b_hybrid",
        features_only: false,
        top_k: 6,
      });
      window.location.href = `/static/results.html?spu=${encodeURIComponent(hit.spu)}`;
    };

    const others = (allHits || []).filter((x) => x.spu !== hit.spu);
    if (others.length) {
      relatedSec.classList.remove("hidden");
      relatedGrid.innerHTML = "";
      for (const rel of others) {
        const a = document.createElement("a");
        a.className = "img-tile";
        a.href = `/static/garment.html?spu=${encodeURIComponent(rel.spu)}`;
        a.innerHTML = `
          <div class="img-tile-frame">
            <img src="${rel.urls.design}" alt="${App.escapeHtml(rel.spu)}" loading="lazy" />
          </div>
          <div class="tile-meta">
            <span class="tile-title">${App.escapeHtml(rel.title || (rel.tags || []).join(" · "))}</span>
            <span class="tile-sub">${App.escapeHtml((rel.tags || []).slice(0, 2).join(" · "))}</span>
          </div>
        `;
        relatedGrid.appendChild(a);
      }
    }
  }

  async function init() {
    const spu = new URLSearchParams(window.location.search).get("spu");
    try {
      let hits = App.loadResult()?.top_k || [];
      if (!hits.length || (spu && !hits.some((hit) => hit.spu === spu))) {
        const boot = await App.fetchBootstrap().catch(() => null);
        const sample = spu && boot?.samples?.find((item) =>
          item.cached_result?.top_k?.some((hit) => hit.spu === spu));
        hits = (spu ? sample?.cached_result : boot?.initial_result)?.top_k || [];
      }

      const hit = spu ? hits.find((item) => item.spu === spu) : hits[0];
      if (hit) {
        renderHit(hit, hits);
        return;
      }
      if (!spu) {
        subEl.textContent = "请从搜索结果中选择纸样";
        return;
      }

      const response = await fetch(`/api/garment/${encodeURIComponent(spu)}`);
      if (response.status === 404) {
        subEl.textContent = `未找到款号 ${spu}`;
        return;
      }
      if (!response.ok) throw new Error("读取纸样失败");
      renderHit(await response.json(), []);
    } catch (_) {
      subEl.textContent = "暂时无法读取纸样";
    }
  }

  init();
})();
