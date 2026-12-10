(function () {
  "use strict";

  const DATA = window.DASHBOARD_DATA;
  const state = {
    window: (DATA && DATA.meta && DATA.meta.default_rolling_window) || 20,
    metric: (DATA && DATA.meta && DATA.meta.default_metric) || "amount",
    group: "ALL",
    query: "",
    range: 120,
    showPrice: true,
    selectedCode: null,
    sortKey: "amount_20_pct",
    sortDir: "desc",
    hoverIndex: null,
  };

  function metricKey() {
    return `${state.metric}_${state.window}`;
  }

  function unitLabel() {
    return state.metric === "amount" ? "亿" : "%";
  }

  function regimeInfo(pct) {
    if (pct === null || pct === undefined) {
      return { label: "样本不足", cls: "regime-mid", color: "#94a3b8" };
    }
    if (pct >= 85) return { label: "极度拥挤", cls: "regime-hot", color: "#c8372d" };
    if (pct >= 65) return { label: "偏热", cls: "regime-warm", color: "#c96a09" };
    if (pct >= 35) return { label: "中性", cls: "regime-mid", color: "#475569" };
    if (pct >= 15) return { label: "偏冷", cls: "regime-cool", color: "#0f766e" };
    return { label: "极度冷清", cls: "regime-cold", color: "#047857" };
  }

  function fmtSigned(val, digits = 2, suffix = "") {
    if (val === null || val === undefined || Number.isNaN(val)) return "--";
    const sign = val > 0 ? "+" : "";
    return `${sign}${val.toFixed(digits)}${suffix}`;
  }

  function fmtPlain(val, digits = 1, suffix = "") {
    if (val === null || val === undefined || Number.isNaN(val)) return "--";
    return `${val.toFixed(digits)}${suffix}`;
  }

  function signClass(val) {
    if (val === null || val === undefined || val === 0) return "muted";
    return val > 0 ? "pos" : "neg";
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function filteredSectors() {
    const q = state.query.trim().toLowerCase();
    return DATA.sectors.filter((s) => {
      if (state.group !== "ALL" && s.group !== state.group) return false;
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        (s.source_name || "").toLowerCase().includes(q) ||
        s.code.toLowerCase().includes(q) ||
        (s.sina_id || "").toLowerCase().includes(q) ||
        s.etf_code.toLowerCase().includes(q) ||
        s.etf_name.toLowerCase().includes(q) ||
        s.group.toLowerCase().includes(q)
      );
    });
  }

  function renderHeader() {
    const { meta } = DATA;
    document.getElementById("latestDate").textContent = meta.latest_trade_date || "--";
    const eff = meta.effective_20d_window || 0;
    const target = meta.target_percentile_window || 250;
    const ratio = Math.min(100, Math.round((eff / target) * 100));
    document.getElementById("sampleProgressText").textContent = `${eff} / ${target} 日`;
    const bar = document.getElementById("sampleProgressBar");
    bar.style.width = `${ratio}%`;
    bar.classList.toggle("full", eff >= target);

    const lf = meta.last_fetch || {};
    const statusDot = document.getElementById("statusDot");
    statusDot.className = `status-dot ${lf.status || "ok"}`;
    const ts = (lf.timestamp_bjt || meta.generated_at_bjt || "--").replace(" CST", "");
    document.getElementById("syncTime").textContent = ts.slice(5, 16);
    document.getElementById("syncStatus").title = `${meta.generated_at_bjt} · 状态: ${lf.status || "ok"}`;

    const banner = document.getElementById("noticeBanner");
    const messages = [];
    let isError = false;
    if (lf.status === "partial") {
      messages.push(
        `最近一次同步部分失败（成功 ${lf.succeeded}/${lf.attempted}），未更新板块保留历史数据：${(
          lf.failed_codes || []
        ).join("、")}。`
      );
    } else if (lf.status === "failed") {
      isError = true;
      messages.push("最近一次云端拉取失败，当前展示为上一次成功同步的历史快照。");
    }
    if (meta.remaining_to_250_days > 0) {
      messages.push(
        `当前处于历史数据积累期：每个板块已存约 ${meta.median_raw_days} 个交易日原始数据（滚动 20 日有效分位样本 ${meta.median_valid_20d} 日），距离完整 250 日窗口还差约 ${meta.remaining_to_250_days} 个交易日；过渡期可切换上方“10日均值”或“净流入占比”交叉观察。`
      );
    }
    if (messages.length) {
      banner.textContent = messages.join(" ");
      banner.classList.toggle("error", isError);
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }

  function renderKpis() {
    const key = metricKey();
    const valid = DATA.sectors.filter((s) => s.metrics[key] && s.metrics[key].pct !== null);
    const hottest = [...valid].sort((a, b) => b.metrics[key].pct - a.metrics[key].pct).slice(0, 3);
    const coldest = [...valid].sort((a, b) => a.metrics[key].pct - b.metrics[key].pct).slice(0, 3);
    const rising = [...valid]
      .filter((s) => s.metrics[key].delta_5d !== null)
      .sort((a, b) => b.metrics[key].delta_5d - a.metrics[key].delta_5d)
      .slice(0, 3);
    const inflow = [...DATA.sectors]
      .filter((s) => s.main_net_yi !== null)
      .sort((a, b) => b.main_net_yi - a.main_net_yi)
      .slice(0, 3);

    const cards = [
      {
        title: "最拥挤 Top 3",
        tag: `${state.window}日分位`,
        items: hottest.map((s) => ({
          s,
          text: fmtPlain(s.metrics[key].pct, 1, "%"),
          cls: "pos",
        })),
      },
      {
        title: "最冷清 Bottom 3",
        tag: `${state.window}日分位`,
        items: coldest.map((s) => ({
          s,
          text: fmtPlain(s.metrics[key].pct, 1, "%"),
          cls: "neg",
        })),
      },
      {
        title: "近5日升温最快",
        tag: "分位变动",
        items: rising.map((s) => ({
          s,
          text: fmtSigned(s.metrics[key].delta_5d, 1, " pt"),
          cls: signClass(s.metrics[key].delta_5d),
        })),
      },
      {
        title: "当日主力净流入居前",
        tag: "亿元",
        items: inflow.map((s) => ({
          s,
          text: fmtSigned(s.main_net_yi, 2, "亿"),
          cls: signClass(s.main_net_yi),
        })),
      },
    ];

    const el = document.getElementById("kpiGrid");
    el.innerHTML = cards
      .map(
        (c) => `
      <div class="kpi-card">
        <div class="kpi-title">
          <span>${c.title}</span>
          <span class="mono">${c.tag}</span>
        </div>
        <div class="kpi-items">
          ${c.items
            .map(
              ({ s, text, cls }) => `
            <button type="button" class="kpi-chip" data-select="${s.code}">
              <span class="kpi-chip-left">
                <strong>${escapeHtml(s.name)}</strong>
                <span class="kpi-chip-code mono">${s.etf_code}</span>
              </span>
              <span class="kpi-chip-val mono ${cls}">${text}</span>
            </button>`
            )
            .join("")}
        </div>
      </div>`
      )
      .join("");

    el.querySelectorAll("[data-select]").forEach((btn) => {
      btn.addEventListener("click", () => selectSector(btn.dataset.select, true));
    });
  }

  function renderGroupPills() {
    const el = document.getElementById("groupPills");
    const counts = { ALL: DATA.sectors.length };
    DATA.sectors.forEach((s) => {
      counts[s.group] = (counts[s.group] || 0) + 1;
    });
    const list = ["ALL", ...DATA.groups];
    el.innerHTML = list
      .map((g) => {
        const label = g === "ALL" ? `全部 (${counts.ALL})` : `${g} (${counts[g] || 0})`;
        return `<button type="button" class="group-pill ${
          state.group === g ? "active" : ""
        }" data-group="${escapeHtml(g)}">${escapeHtml(label)}</button>`;
      })
      .join("");
    el.querySelectorAll(".group-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.group = btn.dataset.group;
        renderGroupPills();
        renderRanking();
        renderTable();
      });
    });
  }

  function renderRanking() {
    const key = metricKey();
    const list = filteredSectors().sort((a, b) => {
      const av = a.metrics[key] && a.metrics[key].pct !== null ? a.metrics[key].pct : -1;
      const bv = b.metrics[key] && b.metrics[key].pct !== null ? b.metrics[key].pct : -1;
      return bv - av;
    });

    const metricDesc =
      state.metric === "amount" ? "主力日均净流入额（亿元）" : "主力日均净流入占比（%）";
    document.getElementById("rankingDesc").textContent =
      `滚动 ${state.window} 日${metricDesc}的历史分位 · 共 ${list.length} 个板块，点击联动右图`;

    const container = document.getElementById("rankingList");
    if (!list.length) {
      container.innerHTML = `<p class="panel-desc" style="padding:20px;text-align:center;">没有匹配的板块或 ETF。</p>`;
      return;
    }

    container.innerHTML = list
      .map((s) => {
        const m = s.metrics[key];
        const pct = m ? m.pct : null;
        const delta = m ? m.delta_5d : null;
        const info = regimeInfo(pct);
        const width = pct !== null ? Math.max(2, Math.min(100, pct)) : 0;
        const arrow = delta === null ? "--" : `${delta > 0 ? "↑" : delta < 0 ? "↓" : "→"}${Math.abs(delta).toFixed(1)}`;
        return `
        <button type="button" class="rank-row ${s.code === state.selectedCode ? "selected" : ""}" data-select="${s.code}">
          <span class="rank-name">
            <strong>${escapeHtml(s.name)}</strong>
            <small class="mono">${s.etf_code} ${escapeHtml(s.etf_name)}</small>
          </span>
          <span class="bar-track">
            <span class="bar-guide" style="left:15%"></span>
            <span class="bar-guide" style="left:50%"></span>
            <span class="bar-guide" style="left:85%"></span>
            <span class="bar-fill" style="width:${width}%;background:${info.color}"></span>
          </span>
          <span class="rank-val mono">
            <strong style="color:${info.color}">${fmtPlain(pct, 1, "%")}</strong>
            <small class="${signClass(delta)}">${arrow}</small>
          </span>
        </button>`;
      })
      .join("");

    container.querySelectorAll("[data-select]").forEach((btn) => {
      btn.addEventListener("click", () => selectSector(btn.dataset.select, false));
    });
  }

  function renderDetail() {
    const sector = DATA.sectors.find((s) => s.code === state.selectedCode) || DATA.sectors[0];
    if (!sector) return;
    state.selectedCode = sector.code;

    const key = metricKey();
    const m = sector.metrics[key];
    const info = regimeInfo(m.pct);

    document.getElementById("detailName").textContent = sector.name;
    document.getElementById("detailEtf").textContent = `${sector.etf_code} · ${sector.etf_name}`;
    document.getElementById("detailGroup").textContent = sector.group;
    const badge = document.getElementById("detailRegime");
    badge.textContent = info.label;
    badge.className = `regime-badge ${info.cls}`;

    document.getElementById("detailSub").textContent =
      `新浪板块 ${sector.sina_id}（${sector.source_name}）· 归档 ${sector.first_date} 至 ${sector.latest_date}（共 ${sector.raw_days} 交易日）`;

    const u = unitLabel();
    const altMetricLabel = state.metric === "amount" ? "净占比分位" : "净额分位";
    const altKey = `${state.metric === "amount" ? "ratio" : "amount"}_${state.window}`;
    const altM = sector.metrics[altKey];

    document.getElementById("detailStats").innerHTML = `
      <div class="stat-box">
        <span class="label">滚动 ${state.window} 日分位</span>
        <span class="value mono" style="color:${info.color}">${fmtPlain(m.pct, 1, "%")}</span>
        <span class="sub mono">基线 ${m.window_used}/${DATA.meta.target_percentile_window} 日 · 5日 ${fmtSigned(m.delta_5d, 1)}</span>
      </div>
      <div class="stat-box">
        <span class="label">滚动 ${state.window} 日均值</span>
        <span class="value mono ${signClass(m.mean)}">${fmtSigned(m.mean, 2, u)}</span>
        <span class="sub mono">${altMetricLabel} ${fmtPlain(altM.pct, 1, "%")}</span>
      </div>
      <div class="stat-box">
        <span class="label">当日主力净流入</span>
        <span class="value mono ${signClass(sector.main_net_yi)}">${fmtSigned(sector.main_net_yi, 2, "亿")}</span>
        <span class="sub mono">净占比 ${fmtSigned(sector.main_net_ratio, 2, "%")}</span>
      </div>
      <div class="stat-box">
        <span class="label">板块成分均价</span>
        <span class="value mono">${fmtPlain(sector.avg_price, 2)}</span>
        <span class="sub mono ${signClass(sector.pct_change)}">平均涨跌 ${fmtSigned(sector.pct_change, 2, "%")}</span>
      </div>`;

    const metricTitle = state.metric === "amount" ? "净流入额" : "净流入占比";
    document.getElementById("pctChartTitle").textContent =
      `滚动 ${state.window} 日${metricTitle} · 历史分位数（0%–100%）`;
    document.getElementById("flowChartTitle").textContent =
      `每日主力${metricTitle}（${u}）与 ${state.window} 日滚动均值`;
    document.getElementById("flowChartLegend").textContent = state.showPrice
      ? "红柱净流入 · 绿柱净流出 · 深线滚动均值 · 灰虚线板块均价"
      : "红柱净流入 · 绿柱净流出 · 深线滚动均值";

    renderLinkedCharts(sector);
  }

  function sliceSeries(series, maxLen) {
    const total = series.dates.length;
    const start = Math.max(0, total - maxLen);
    const out = {};
    Object.keys(series).forEach((k) => {
      out[k] = series[k].slice(start);
    });
    return out;
  }

  function pickTickIndices(n, count) {
    if (n <= 1) return [0];
    const step = (n - 1) / (count - 1);
    const set = new Set();
    for (let i = 0; i < count; i += 1) {
      set.add(Math.round(i * step));
    }
    return [...set];
  }

  function buildPolyline(xs, ys) {
    const segments = [];
    let current = [];
    for (let i = 0; i < ys.length; i += 1) {
      if (ys[i] === null || ys[i] === undefined) {
        if (current.length) {
          segments.push(current);
          current = [];
        }
      } else {
        current.push(`${xs[i].toFixed(1)},${ys[i].toFixed(1)}`);
      }
    }
    if (current.length) segments.push(current);
    return segments
      .map((seg) => seg.map((pt, idx) => `${idx === 0 ? "M" : "L"}${pt}`).join(" "))
      .join(" ");
  }

  function renderLinkedCharts(sector) {
    const s = sliceSeries(sector.series, state.range);
    const key = metricKey();
    const dates = s.dates;
    const pctVals = s[`${key}_pct`] || [];
    const meanVals = s[`${key}_mean`] || [];
    const rawVals = s[state.metric] || [];
    const closeVals = s.avg_price || [];
    const n = dates.length;
    if (!n) return;

    const W = 740;
    const padL = 48;
    const padR = state.showPrice ? 52 : 18;
    const plotW = W - padL - padR;
    const xOf = (i) => (n === 1 ? padL + plotW / 2 : padL + (i / (n - 1)) * plotW);
    const xs = dates.map((_, i) => xOf(i));
    const xTicks = pickTickIndices(n, Math.min(5, n));

    // Chart 1: Percentile
    const H1 = 215;
    const p1T = 14;
    const p1B = 26;
    const plotH1 = H1 - p1T - p1B;
    const y1 = (v) => p1T + (1 - v / 100) * plotH1;
    const pctYs = pctVals.map((v) => (v === null ? null : y1(v)));
    const pctPath = buildPolyline(xs, pctYs);
    const lastIdx = pctVals.reduce((acc, v, idx) => (v !== null ? idx : acc), -1);
    const lastColor = lastIdx >= 0 ? regimeInfo(pctVals[lastIdx]).color : "#1d4ed8";

    const pctSvg = `
      <svg viewBox="0 0 ${W} ${H1}" data-chart="pct" role="img" aria-label="历史分位数曲线">
        <rect x="${padL}" y="${y1(100)}" width="${plotW}" height="${y1(85) - y1(100)}" fill="#fdeceb" opacity="0.72" />
        <rect x="${padL}" y="${y1(15)}" width="${plotW}" height="${y1(0) - y1(15)}" fill="#dcf3ea" opacity="0.72" />
        ${[0, 15, 50, 85, 100]
          .map(
            (lvl) => `
          <line x1="${padL}" y1="${y1(lvl)}" x2="${padL + plotW}" y2="${y1(lvl)}"
                stroke="${lvl === 85 ? "#e59a94" : lvl === 15 ? "#87cdb3" : "#dce1e9"}"
                stroke-dasharray="${lvl === 0 || lvl === 100 ? "none" : "4 3"}" stroke-width="1" />
          <text x="${padL - 7}" y="${y1(lvl) + 3.5}" text-anchor="end" fill="#64748b" font-size="10.5" class="mono">${lvl}%</text>`
          )
          .join("")}
        ${xTicks
          .map(
            (idx) => `
          <text x="${xOf(idx)}" y="${H1 - 8}" text-anchor="middle" fill="#64748b" font-size="10" class="mono">${dates[idx].slice(5)}</text>`
          )
          .join("")}
        ${pctPath ? `<path d="${pctPath}" fill="none" stroke="#1e293b" stroke-width="2.1" stroke-linejoin="round" stroke-linecap="round" />` : `<text x="${W / 2}" y="${H1 / 2}" text-anchor="middle" fill="#94a3b8" font-size="12">有效滚动样本不足 ${DATA.meta.min_percentile_samples} 日</text>`}
        ${lastIdx >= 0 ? `<circle cx="${xs[lastIdx]}" cy="${pctYs[lastIdx]}" r="4.2" fill="${lastColor}" stroke="#fff" stroke-width="1.6" />` : ""}
        <line class="crosshair hidden" x1="0" y1="${p1T}" x2="0" y2="${p1T + plotH1}" stroke="#64748b" stroke-dasharray="3 2" stroke-width="1" />
        <circle class="hover-dot hidden" cx="0" cy="0" r="4.2" fill="#1d4ed8" stroke="#fff" stroke-width="1.6" />
        <rect class="hit-area" x="${padL}" y="${p1T}" width="${plotW}" height="${plotH1}" fill="transparent" />
      </svg>`;

    // Chart 2: Daily flow histogram + rolling mean + optional close index
    const H2 = 215;
    const p2T = 14;
    const p2B = 26;
    const plotH2 = H2 - p2T - p2B;
    const finiteFlows = [...rawVals, ...meanVals].filter((v) => v !== null);
    const maxAbs = Math.max(0.1, ...finiteFlows.map((v) => Math.abs(v))) * 1.12;
    const y2 = (v) => p2T + ((maxAbs - v) / (2 * maxAbs)) * plotH2;
    const zeroY = y2(0);
    const barW = Math.max(1.5, Math.min(7.5, (plotW / Math.max(n, 1)) * 0.66));
    const meanYs = meanVals.map((v) => (v === null ? null : y2(v)));
    const meanPath = buildPolyline(xs, meanYs);

    let pricePath = "";
    let priceTicksSvg = "";
    if (state.showPrice) {
      const validClose = closeVals.filter((v) => v !== null);
      if (validClose.length >= 2) {
        const cMin = Math.min(...validClose);
        const cMax = Math.max(...validClose);
        const cPad = (cMax - cMin) * 0.08 || 1;
        const lo = cMin - cPad;
        const hi = cMax + cPad;
        const yc = (v) => p2T + ((hi - v) / (hi - lo)) * plotH2;
        pricePath = buildPolyline(
          xs,
          closeVals.map((v) => (v === null ? null : yc(v)))
        );
        priceTicksSvg = [hi, (hi + lo) / 2, lo]
          .map(
            (cv) => `
          <text x="${padL + plotW + 6}" y="${yc(cv) + 3.5}" text-anchor="start" fill="#94a3b8" font-size="9.5" class="mono">${cv >= 100 ? cv.toFixed(0) : cv.toFixed(1)}</text>`
          )
          .join("");
      }
    }

    const u = unitLabel();
    const flowTicks = [maxAbs * 0.85, 0, -maxAbs * 0.85];
    const barsSvg = rawVals
      .map((v, i) => {
        if (v === null) return "";
        const top = v >= 0 ? y2(v) : zeroY;
        const h = Math.max(0.8, Math.abs(y2(v) - zeroY));
        const fill = v >= 0 ? "rgba(200, 55, 45, 0.42)" : "rgba(4, 120, 87, 0.38)";
        return `<rect x="${(xs[i] - barW / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${barW.toFixed(
          1
        )}" height="${h.toFixed(1)}" fill="${fill}" />`;
      })
      .join("");

    const flowSvg = `
      <svg viewBox="0 0 ${W} ${H2}" data-chart="flow" role="img" aria-label="每日主力资金流向与滚动均值">
        ${flowTicks
          .map(
            (fv) => `
          <line x1="${padL}" y1="${y2(fv)}" x2="${padL + plotW}" y2="${y2(fv)}"
                stroke="${fv === 0 ? "#94a3b8" : "#e2e6ee"}"
                stroke-dasharray="${fv === 0 ? "none" : "4 3"}" stroke-width="1" />
          <text x="${padL - 7}" y="${y2(fv) + 3.5}" text-anchor="end" fill="#64748b" font-size="10" class="mono">${fv === 0 ? "0" : fv.toFixed(1)}${fv === 0 ? "" : u}</text>`
          )
          .join("")}
        ${priceTicksSvg}
        ${xTicks
          .map(
            (idx) => `
          <text x="${xOf(idx)}" y="${H2 - 8}" text-anchor="middle" fill="#64748b" font-size="10" class="mono">${dates[idx].slice(5)}</text>`
          )
          .join("")}
        ${barsSvg}
        ${pricePath ? `<path d="${pricePath}" fill="none" stroke="#64748b" stroke-width="1.35" stroke-dasharray="4 3" opacity="0.85" />` : ""}
        ${meanPath ? `<path d="${meanPath}" fill="none" stroke="#0f172a" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />` : ""}
        <line class="crosshair hidden" x1="0" y1="${p2T}" x2="0" y2="${p2T + plotH2}" stroke="#64748b" stroke-dasharray="3 2" stroke-width="1" />
        <circle class="hover-dot hidden" cx="0" cy="0" r="3.8" fill="#0f172a" stroke="#fff" stroke-width="1.5" />
        <rect class="hit-area" x="${padL}" y="${p2T}" width="${plotW}" height="${plotH2}" fill="transparent" />
      </svg>`;

    const pctWrap = document.getElementById("pctChartWrap");
    const flowWrap = document.getElementById("flowChartWrap");
    pctWrap.innerHTML = pctSvg;
    flowWrap.innerHTML = flowSvg;

    const svg1 = pctWrap.querySelector("svg");
    const svg2 = flowWrap.querySelector("svg");
    const ch1 = svg1.querySelector(".crosshair");
    const ch2 = svg2.querySelector(".crosshair");
    const dot1 = svg1.querySelector(".hover-dot");
    const dot2 = svg2.querySelector(".hover-dot");
    const tooltip = document.getElementById("chartTooltip");

    function hideHover() {
      ch1.classList.add("hidden");
      ch2.classList.add("hidden");
      dot1.classList.add("hidden");
      dot2.classList.add("hidden");
      tooltip.classList.add("hidden");
    }

    function showHover(clientX, clientY, targetSvg) {
      const rect = targetSvg.getBoundingClientRect();
      const relX = ((clientX - rect.left) / rect.width) * W;
      const frac = Math.max(0, Math.min(1, (relX - padL) / plotW));
      const idx = n === 1 ? 0 : Math.round(frac * (n - 1));
      const cx = xs[idx];

      ch1.setAttribute("x1", cx);
      ch1.setAttribute("x2", cx);
      ch1.classList.remove("hidden");
      ch2.setAttribute("x1", cx);
      ch2.setAttribute("x2", cx);
      ch2.classList.remove("hidden");

      if (pctYs[idx] !== null) {
        dot1.setAttribute("cx", cx);
        dot1.setAttribute("cy", pctYs[idx]);
        dot1.setAttribute("fill", regimeInfo(pctVals[idx]).color);
        dot1.classList.remove("hidden");
      } else {
        dot1.classList.add("hidden");
      }

      if (meanYs[idx] !== null) {
        dot2.setAttribute("cx", cx);
        dot2.setAttribute("cy", meanYs[idx]);
        dot2.classList.remove("hidden");
      } else {
        dot2.classList.add("hidden");
      }

      tooltip.innerHTML = `
        <div class="tt-date mono">${dates[idx]} · ${escapeHtml(sector.name)}</div>
        <div class="tt-row"><span class="tt-k">${state.window}日均值分位</span><strong class="mono">${fmtPlain(pctVals[idx], 1, "%")}</strong></div>
        <div class="tt-row"><span class="tt-k">${state.window}日滚动均值</span><span class="mono">${fmtSigned(meanVals[idx], 2, u)}</span></div>
        <div class="tt-row"><span class="tt-k">当日主力净流入</span><span class="mono">${fmtSigned(s.amount[idx], 2, "亿")}</span></div>
        <div class="tt-row"><span class="tt-k">当日主力净占比</span><span class="mono">${fmtSigned(s.ratio[idx], 2, "%")}</span></div>
        <div class="tt-row"><span class="tt-k">当日全资金净流</span><span class="mono">${fmtSigned(s.total_amount ? s.total_amount[idx] : null, 2, "亿")}</span></div>
        <div class="tt-row"><span class="tt-k">均价 / 涨跌</span><span class="mono">${fmtPlain(closeVals[idx], 2)} (${fmtSigned(s.pct_change[idx], 2, "%")})</span></div>`;
      tooltip.classList.remove("hidden");

      const ttRect = tooltip.getBoundingClientRect();
      let left = clientX + 14;
      let top = clientY - ttRect.height / 2;
      if (left + ttRect.width > window.innerWidth - 10) left = clientX - ttRect.width - 14;
      if (top < 10) top = 10;
      if (top + ttRect.height > window.innerHeight - 10) {
        top = window.innerHeight - ttRect.height - 10;
      }
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
    }

    [svg1, svg2].forEach((svgEl) => {
      const hit = svgEl.querySelector(".hit-area");
      hit.addEventListener("pointermove", (e) => showHover(e.clientX, e.clientY, svgEl));
      hit.addEventListener("pointerleave", hideHover);
    });
  }

  function renderSparkline(values) {
    if (!values || values.length < 2) return `<span class="muted">--</span>`;
    const w = 78;
    const h = 22;
    const pts = values
      .map((v, i) => {
        const x = (i / (values.length - 1)) * (w - 4) + 2;
        const y = h - 2 - (v / 100) * (h - 4);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const color = regimeInfo(values[values.length - 1]).color;
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
      <line x1="0" y1="${(h - 2 - 0.85 * (h - 4)).toFixed(1)}" x2="${w}" y2="${(h - 2 - 0.85 * (h - 4)).toFixed(1)}" stroke="#f1c5c1" stroke-width="1" />
      <line x1="0" y1="${(h - 2 - 0.15 * (h - 4)).toFixed(1)}" x2="${w}" y2="${(h - 2 - 0.15 * (h - 4)).toFixed(1)}" stroke="#b8e4d4" stroke-width="1" />
      <polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" />
    </svg>`;
  }

  function sortValue(s, key) {
    switch (key) {
      case "name":
        return s.name;
      case "pct_change":
        return s.pct_change;
      case "main_net_yi":
        return s.main_net_yi;
      case "amount_20_mean":
        return s.metrics.amount_20.mean;
      case "amount_20_pct":
      case "rank":
        return s.metrics.amount_20.pct;
      case "amount_20_delta":
        return s.metrics.amount_20.delta_5d;
      case "amount_10_pct":
        return s.metrics.amount_10.pct;
      case "ratio_20_pct":
        return s.metrics.ratio_20.pct;
      case "window_used":
        return s.metrics.amount_20.window_used;
      default:
        return s.metrics.amount_20.pct;
    }
  }

  function renderTable() {
    const rows = filteredSectors().sort((a, b) => {
      const av = sortValue(a, state.sortKey);
      const bv = sortValue(b, state.sortKey);
      if (typeof av === "string" || typeof bv === "string") {
        const cmp = String(av).localeCompare(String(bv), "zh-CN");
        return state.sortDir === "asc" ? cmp : -cmp;
      }
      const an = av === null || av === undefined ? -Infinity : av;
      const bn = bv === null || bv === undefined ? -Infinity : bv;
      return state.sortDir === "asc" ? an - bn : bn - an;
    });

    document.getElementById("tableCount").textContent = `显示 ${rows.length} / ${DATA.sectors.length} 个板块`;
    const headers = document.querySelectorAll("#sectorTable thead th[data-sort]");
    headers.forEach((th) => {
      th.classList.remove("sorted-asc", "sorted-desc");
      if (th.dataset.sort === state.sortKey) {
        th.classList.add(state.sortDir === "asc" ? "sorted-asc" : "sorted-desc");
      }
    });

    const target = DATA.meta.target_percentile_window || 250;
    const tbody = document.getElementById("tableBody");
    tbody.innerHTML = rows
      .map((s, idx) => {
        const a20 = s.metrics.amount_20;
        const a10 = s.metrics.amount_10;
        const r20 = s.metrics.ratio_20;
        const info = regimeInfo(a20.pct);
        return `
        <tr class="${s.code === state.selectedCode ? "selected" : ""}" data-select="${s.code}">
          <td class="mono muted">${idx + 1}</td>
          <td>
            <span class="tbl-sector">
              <strong>${escapeHtml(s.name)}</strong>
              <span class="tbl-etf mono">${s.etf_code} ${escapeHtml(s.etf_name)}</span>
            </span>
          </td>
          <td class="num mono ${signClass(s.pct_change)}">${fmtSigned(s.pct_change, 2, "%")}</td>
          <td class="num mono ${signClass(s.main_net_yi)}">${fmtSigned(s.main_net_yi, 2)}</td>
          <td class="num mono ${signClass(a20.mean)}">${fmtSigned(a20.mean, 2)}</td>
          <td class="num mono"><strong style="color:${info.color}">${fmtPlain(a20.pct, 1, "%")}</strong></td>
          <td class="num mono ${signClass(a20.delta_5d)}">${fmtSigned(a20.delta_5d, 1)}</td>
          <td class="num mono">${fmtPlain(a10.pct, 1, "%")}</td>
          <td class="num mono">${fmtPlain(r20.pct, 1, "%")}</td>
          <td class="num mono muted">${a20.window_used}/${target}</td>
          <td>${renderSparkline(s.sparkline_20)}</td>
          <td><span class="regime-badge ${info.cls}">${info.label}</span></td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll("tr[data-select]").forEach((tr) => {
      tr.addEventListener("click", () => selectSector(tr.dataset.select, true));
    });
  }

  function selectSector(code, scrollToDetail) {
    state.selectedCode = code;
    renderRanking();
    renderDetail();
    renderTable();
    if (scrollToDetail) {
      document.getElementById("detailPanel").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function bindControls() {
    document.querySelectorAll("#windowToggle button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.window = Number(btn.dataset.window);
        document.querySelectorAll("#windowToggle button").forEach((b) =>
          b.classList.toggle("active", b === btn)
        );
        renderKpis();
        renderRanking();
        renderDetail();
      });
    });

    document.querySelectorAll("#metricToggle button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.metric = btn.dataset.metric;
        document.querySelectorAll("#metricToggle button").forEach((b) =>
          b.classList.toggle("active", b === btn)
        );
        renderKpis();
        renderRanking();
        renderDetail();
      });
    });

    document.querySelectorAll("#rangeToggle button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.range = Number(btn.dataset.range);
        document.querySelectorAll("#rangeToggle button").forEach((b) =>
          b.classList.toggle("active", b === btn)
        );
        renderDetail();
      });
    });

    document.getElementById("showPriceToggle").addEventListener("change", (e) => {
      state.showPrice = e.target.checked;
      renderDetail();
    });

    document.getElementById("searchInput").addEventListener("input", (e) => {
      state.query = e.target.value;
      renderRanking();
      renderTable();
    });

    document.querySelectorAll("#sectorTable thead th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
        } else {
          state.sortKey = key;
          state.sortDir = key === "name" ? "asc" : "desc";
        }
        renderTable();
      });
    });
  }

  function init() {
    if (!DATA || !Array.isArray(DATA.sectors) || !DATA.sectors.length) {
      document.getElementById("emptyState").classList.remove("hidden");
      document.getElementById("mainWorkspace").classList.add("hidden");
      document.querySelector(".table-panel").classList.add("hidden");
      document.querySelector(".toolbar").classList.add("hidden");
      document.getElementById("kpiGrid").classList.add("hidden");
      if (DATA && DATA.meta) renderHeader();
      return;
    }
    state.selectedCode = DATA.sectors[0].code;
    bindControls();
    renderHeader();
    renderKpis();
    renderGroupPills();
    renderRanking();
    renderDetail();
    renderTable();
  }

  init();
})();
