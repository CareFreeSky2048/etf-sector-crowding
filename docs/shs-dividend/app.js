(function () {
  "use strict";

  const DATA = window.__SHS_CROWDING_DATA__;
  if (!DATA) {
    document.body.innerHTML =
      '<div style="padding:40px;font-family:sans-serif">未检测到 <code>dashboard_data.js</code>，请先运行 <code>python scripts/fetch_and_build.py</code>。</div>';
    return;
  }

  const state = {
    baseline: "250", // "250" | "500"
    range: "250",    // "60" | "120" | "250" | "all"
    overlay: "close",// "close" | "nav" | "rel"
    subTab: "dims",  // "dims" | "turnover" | "erp" | "momvol"
  };

  function fmt(v, digits = 2, suffix = "") {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    return Number(v).toFixed(digits) + suffix;
  }

  function fmtSigned(v, digits = 2, suffix = "") {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    const n = Number(v);
    const sign = n > 0 ? "+" : "";
    return sign + n.toFixed(digits) + suffix;
  }

  function dirClass(v) {
    if (v === null || v === undefined || Number(v) === 0) return "flat";
    return Number(v) > 0 ? "up" : "down";
  }

  function regimeOf(score) {
    if (score === null || score === undefined) return { key: "na", label: "数据不足", color: "#64748b" };
    const th = DATA.meta.thresholds;
    if (score >= th.hot) return { key: "hot", label: "过热警戒", color: "#c8372d" };
    if (score >= th.warm) return { key: "warm", label: "偏热", color: "#c96a09" };
    if (score <= th.cold) return { key: "cold", label: "极度冷清", color: "#047857" };
    if (score <= th.cool) return { key: "cool", label: "偏冷", color: "#0f766e" };
    return { key: "mid", label: "中性", color: "#475569" };
  }

  function getFilteredSeries() {
    const base = DATA.series.filter((r) =>
      state.baseline === "500" ? r.composite_500 !== null : r.composite_250 !== null
    );
    if (state.range === "all") return base;
    const n = parseInt(state.range, 10);
    return base.slice(-n);
  }

  function renderMeta() {
    const m = DATA.meta;
    const l = DATA.latest;
    const chips = [
      { k: "931157 指数最新日", v: `${m.latest_index_date}`, sub: `${fmt(l.close, 2)} (${fmtSigned(l.chg_pct, 2, "%")})`, cls: dirClass(l.chg_pct) },
      { k: "007751 最新净值", v: `${fmt(l.fund_latest_nav, 4)}`, sub: `${l.fund_latest_date || ""} (${fmtSigned(l.fund_latest_pct, 2, "%")})`, cls: dirClass(l.fund_latest_pct) },
      { k: "有效历史样本", v: `${m.valid_days_250} 交易日`, sub: `${m.history_start} 起`, cls: "" },
      { k: "最近同步（北京时间）", v: m.generated_at_cst, sub: "全自动公开接口", cls: "" },
    ];
    document.getElementById("meta-chips").innerHTML = chips
      .map(
        (c) => `
      <div class="meta-chip">
        <span class="k">${c.k}</span>
        <span class="v mono">${c.v}</span>
        <span class="k mono ${c.cls}">${c.sub}</span>
      </div>`
      )
      .join("");
  }

  function renderHeroAndDiagnosis() {
    const l = DATA.latest;
    const b = state.baseline;
    const score = b === "500" ? l.composite_500 : l.composite_250;
    const reg = regimeOf(score);
    const pos = score === null || score === undefined ? 50 : Math.max(0, Math.min(100, score));

    const ser = getFilteredSeries();
    const prev5 = ser.length >= 6 ? ser[ser.length - 6] : null;
    const sKey = b === "500" ? "composite_500" : "composite_250";
    const delta5 = prev5 && prev5[sKey] !== null && score !== null ? score - prev5[sKey] : l.comp_delta_5d;

    document.getElementById("hero-score-card").innerHTML = `
      <div class="hero-top">
        <div>
          <div style="font-size:12.5px;color:var(--ink-muted);font-weight:600">综合拥挤度（${b}日基线）</div>
          <div class="hero-score-val mono" style="color:${reg.color}">${fmt(score, 1, "%")}</div>
        </div>
        <div style="text-align:right">
          <span class="pill pill-${reg.key}">${reg.label}</span>
          <div class="mono ${dirClass(delta5)}" style="font-size:12.5px;margin-top:6px;font-weight:700">
            近5日 ${fmtSigned(delta5, 1, " pt")}
          </div>
        </div>
      </div>
      <div class="thermo-wrap">
        <div class="thermo-track">
          <div class="thermo-marker" style="left:${pos}%"></div>
        </div>
        <div class="thermo-scale mono">
          <span>0% 极冷</span><span>20%</span><span>35% 偏冷</span><span>65% 偏热</span><span>80% 过热</span><span>100%</span>
        </div>
      </div>
      <div class="mini-stats">
        <div class="mini-stat">
          <div class="k">931157 近5日</div>
          <div class="v mono ${dirClass(l.index_5d_chg_pct)}">${fmtSigned(l.index_5d_chg_pct, 2, "%")}</div>
        </div>
        <div class="mini-stat">
          <div class="k">931157 近20日</div>
          <div class="v mono ${dirClass(l.index_20d_chg_pct)}">${fmtSigned(l.index_20d_chg_pct, 2, "%")}</div>
        </div>
        <div class="mini-stat">
          <div class="k">007751 近5日</div>
          <div class="v mono ${dirClass(l.fund_5d_chg_pct)}">${fmtSigned(l.fund_5d_chg_pct, 2, "%")}</div>
        </div>
      </div>
    `;

    const d = DATA.diagnosis;
    document.getElementById("diagnosis-card").innerHTML = `
      <div class="diag-header">
        <span class="pill pill-${d.state_key}">慢涨诊断结论</span>
        <h2 class="diag-title">${d.headline}</h2>
      </div>
      <p class="diag-summary">${d.summary}</p>
      <ul class="diag-bullets">
        ${d.bullets.map((bText) => `<li>${bText}</li>`).join("")}
      </ul>
    `;
  }

  function renderDimCards() {
    const l = DATA.latest;
    const b = state.baseline;
    const v = DATA.valuation_anchor;
    const cards = [
      {
        name: "1. 交易拥挤度",
        weight: "权重 35%",
        score: b === "500" ? l.dim_turnover_500 : l.dim_turnover_250,
        color: "var(--c-turn)",
        rows: [
          ["当日跨市场成交占比", fmt(l.turnover_share_pct, 2, "%")],
          ["20日均值占比", fmt(l.turnover_share_ma20_pct, 2, "%")],
          ["5日短周期敏感分位", fmt(l.dim_turnover_short_250, 1, "%")],
          ["931157 当日成交额", fmt(l.turnover_931157_yi, 1, " 亿")],
        ],
      },
      {
        name: "2. 资金与行业热度",
        weight: "权重 25%",
        score: b === "500" ? l.dim_flow_500 : l.dim_flow_250,
        color: "var(--c-flow)",
        rows: [
          ["007751 行业加权分位", fmt(l.weighted_sector_pct_250, 1, "%")],
          ["A+H双红利ETF成交分位", fmt(l.etf_heat_pct_250, 1, "%")],
          ["南向资金20日分位", fmt(l.southbound_pct_250, 1, "%")],
          ["南向20日均净买入", fmtSigned(l.southbound_ma20_yi, 1, " 亿/日")],
        ],
      },
      {
        name: "3. 估值与股息锚",
        weight: "权重 25%",
        score: b === "500" ? l.dim_valuation_500 : l.dim_valuation_250,
        color: "var(--c-val)",
        rows: [
          ["盈利收益率利差 ERP", fmtSigned(l.erp_pct, 2, "%")],
          ["CSI PE / 10Y国债", `${fmt(l.pe, 2)} / ${fmt(l.yield_10y, 2, "%")}`],
          ["蛋卷官方股息率", fmt(v.dividend_yield_pct, 2, "%")],
          ["股息率 − 10Y国债", fmtSigned(v.dividend_spread_pct, 2, "%")],
        ],
      },
      {
        name: "4. 波动与斜率",
        weight: "权重 15%",
        score: b === "500" ? l.dim_momvol_500 : l.dim_momvol_250,
        color: "var(--c-mv)",
        rows: [
          ["60日均线乖离率", fmtSigned(l.bias60_pct, 2, "%")],
          ["20日日波动率", fmt(l.vol20_pct, 2, "%")],
          ["波动率比值 (20/120日)", fmt(l.vol_ratio, 2, "x")],
          ["低波属性状态", l.vol_ratio !== null && l.vol_ratio >= 1.35 ? "波动放大警戒" : "低波特征完好"],
        ],
      },
    ];

    document.getElementById("dim-cards").innerHTML = cards
      .map((c) => {
        const reg = regimeOf(c.score);
        const w = c.score === null || c.score === undefined ? 0 : Math.max(0, Math.min(100, c.score));
        return `
        <article class="card dim-card">
          <div class="dim-head">
            <span class="dim-name">${c.name}</span>
            <span class="dim-weight">${c.weight}</span>
          </div>
          <div class="dim-value-row">
            <span class="dim-score mono" style="color:${reg.color}">${fmt(c.score, 1, "%")}</span>
            <span class="pill pill-${reg.key}">${reg.label}</span>
          </div>
          <div class="bar-bg">
            <div class="bar-fill" style="width:${w}%;background:${reg.color}"></div>
          </div>
          <div class="dim-details">
            ${c.rows
              .map(
                ([k, val]) => `<div class="row"><span>${k}</span><span class="mono" style="font-weight:600;color:var(--ink)">${val}</span></div>`
              )
              .join("")}
          </div>
        </article>`;
      })
      .join("");
  }

  function renderSectorTableAndSideCards() {
    document.getElementById("sector-note").textContent =
      `权重基准：${DATA.meta.holdings_report_date} 中报全持仓。${DATA.meta.holdings_source_note}`;

    document.getElementById("sector-tbody").innerHTML = DATA.weighted_sectors
      .map((s) => {
        const reg = regimeOf(s.pct_250);
        return `
        <tr>
          <td><strong>${s.name}</strong> <span style="color:var(--ink-muted);font-size:11.5px">${s.etf}</span></td>
          <td class="num mono">${fmt(s.fund_weight_pct, 2, "%")}</td>
          <td class="num mono">${fmt(s.norm_weight_pct, 1, "%")}</td>
          <td class="num mono" style="font-weight:700;color:${reg.color}">${fmt(s.pct_250, 1, "%")}</td>
          <td class="num mono ${dirClass(s.delta_5d)}">${fmtSigned(s.delta_5d, 1)}</td>
          <td class="num mono ${dirClass(s.r0_ma20_yi)}">${fmtSigned(s.r0_ma20_yi, 2, " 亿")}</td>
          <td><span class="pill pill-${reg.key}">${reg.label}</span></td>
        </tr>`;
      })
      .join("");

    // Valuation & Proxy ETF card
    const v = DATA.valuation_anchor;
    const etfsHtml = (DATA.proxy_etfs || [])
      .map(
        (e) => `
      <div class="row" style="display:flex;justify-content:space-between;padding:6px 0;border-top:1px solid var(--border);font-size:12.5px">
        <span><strong>${e.code}</strong> ${e.name} <span style="color:var(--ink-muted)">(${e.market})</span></span>
        <span class="mono">${fmt(e.close, 3)} <span class="${dirClass(e.chg_pct)}">(${fmtSigned(e.chg_pct, 2, "%")})</span> · 均额 ${fmt(e.turnover_ma20_yi, 1, "亿")}</span>
      </div>`
      )
      .join("");

    document.getElementById("valuation-card").innerHTML = `
      <h2 style="margin:0;font-size:16px">CSI931157 官方估值锚与双代理 ETF</h2>
      <p class="section-sub">蛋卷官方估值截面（${v.date || "最新"}）+ A/H 红利低波场内代理</p>
      <div class="kv-grid">
        <div class="kv-box">
          <div class="k">官方股息率 / 股息利差</div>
          <div class="v mono" style="color:var(--cool)">${fmt(v.dividend_yield_pct, 2, "%")}</div>
          <div class="sub mono">减10Y国债 = ${fmtSigned(v.dividend_spread_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">PE / 历史分位</div>
          <div class="v mono">${fmt(v.pe, 2)}</div>
          <div class="sub mono">历史分位 ${fmt(v.pe_percentile, 1, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">PB / 历史分位</div>
          <div class="v mono">${fmt(v.pb, 2)}</div>
          <div class="sub mono">历史分位 ${fmt(v.pb_percentile, 1, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">指数 ROE</div>
          <div class="v mono">${fmt(v.roe_pct, 2, "%")}</div>
          <div class="sub">高盈利支撑持续分红</div>
        </div>
      </div>
      <div style="margin-top:12px">${etfsHtml}</div>
    `;

    // Recent 007751 NAV card
    const navs = (DATA.latest.recent_fund_navs || []).slice().reverse();
    document.getElementById("recent-nav-card").innerHTML = `
      <h2 style="margin:0;font-size:16px">007751 近 8 个交易日净值轨迹</h2>
      <p class="section-sub">直接核对“最近几天慢慢上涨”的真实节奏</p>
      <div class="table-wrap" style="margin-top:8px">
        <table class="data-table">
          <thead>
            <tr><th>日期</th><th class="num">单位净值</th><th class="num">日涨跌幅</th></tr>
          </thead>
          <tbody>
            ${navs
              .map(
                (r) => `
              <tr>
                <td class="mono">${r.date}</td>
                <td class="num mono" style="font-weight:700">${fmt(r.nav, 4)}</td>
                <td class="num mono ${dirClass(r.pct)}" style="font-weight:700">${fmtSigned(r.pct, 2, "%")}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // -------------------- Generic Dual/Multi-Line SVG Chart --------------------

  function buildPath(points) {
    let d = "";
    let started = false;
    for (const pt of points) {
      if (pt === null) {
        started = false;
        continue;
      }
      d += (started ? "L" : "M") + pt[0].toFixed(1) + "," + pt[1].toFixed(1);
      started = true;
    }
    return d;
  }

  function renderMainChart() {
    const svg = document.getElementById("main-chart-svg");
    const tooltip = document.getElementById("main-tooltip");
    const wrap = document.getElementById("main-chart-wrap");
    const rows = getFilteredSeries();
    if (!rows.length) return;

    const W = Math.max(640, wrap.clientWidth || 960);
    const H = 340;
    const pad = { l: 48, r: 58, t: 18, b: 30 };
    const cw = W - pad.l - pad.r;
    const ch = H - pad.t - pad.b;

    const scoreKey = state.baseline === "500" ? "composite_500" : "composite_250";
    const scores = rows.map((r) => r[scoreKey]);

    // Overlay series
    let overlayLabel = "931157 收盘点位";
    let overlayVals = [];
    if (state.overlay === "close") {
      overlayLabel = "931157 指数点位";
      overlayVals = rows.map((r) => r.close);
    } else if (state.overlay === "nav") {
      overlayLabel = "007751 单位净值";
      overlayVals = rows.map((r) => r.nav_007751);
    } else {
      overlayLabel = "931157 / 沪深300 相对强弱（起点=100）";
      let baseRatio = null;
      overlayVals = rows.map((r) => {
        if (!r.close || !r.hs300) return null;
        const ratio = r.close / r.hs300;
        if (baseRatio === null) baseRatio = ratio;
        return (ratio / baseRatio) * 100.0;
      });
    }

    const validOv = overlayVals.filter((v) => v !== null);
    let ovMin = Math.min(...validOv);
    let ovMax = Math.max(...validOv);
    const ovSpan = ovMax - ovMin || 1;
    ovMin -= ovSpan * 0.08;
    ovMax += ovSpan * 0.08;

    const xAt = (i) => pad.l + (rows.length === 1 ? cw / 2 : (i / (rows.length - 1)) * cw);
    const yLeft = (v) => pad.t + ch - (v / 100) * ch;
    const yRight = (v) => pad.t + ch - ((v - ovMin) / (ovMax - ovMin)) * ch;

    const compPts = scores.map((v, i) => (v === null ? null : [xAt(i), yLeft(v)]));
    const ovPts = overlayVals.map((v, i) => (v === null ? null : [xAt(i), yRight(v)]));

    // Horizontal ticks
    const yTicks = [0, 20, 35, 50, 65, 80, 100];
    const gridSvg = yTicks
      .map((t) => {
        const y = yLeft(t);
        return `
          <line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="${t === 80 ? "#f3b4af" : t === 35 ? "#a7dfd6" : "#eceff4"}" stroke-dasharray="${t === 80 || t === 35 ? "4,4" : ""}" />
          <text x="${pad.l - 8}" y="${y + 4}" text-anchor="end" fill="#718096" font-size="11" class="mono">${t}%</text>`;
      })
      .join("");

    // Right ticks
    const rSteps = 4;
    let rightSvg = "";
    for (let k = 0; k <= rSteps; k++) {
      const val = ovMin + ((ovMax - ovMin) * k) / rSteps;
      const y = yRight(val);
      const label = state.overlay === "nav" ? val.toFixed(3) : val.toFixed(state.overlay === "rel" ? 1 : 0);
      rightSvg += `<text x="${W - pad.r + 8}" y="${y + 4}" text-anchor="start" fill="#4a5568" font-size="11" class="mono">${label}</text>`;
    }

    // X ticks
    const xStep = Math.max(1, Math.floor(rows.length / 6));
    let xSvg = "";
    for (let i = 0; i < rows.length; i += xStep) {
      xSvg += `<text x="${xAt(i)}" y="${H - 8}" text-anchor="middle" fill="#718096" font-size="11" class="mono">${rows[i].date.slice(2)}</text>`;
    }
    if ((rows.length - 1) % xStep > xStep / 2) {
      xSvg += `<text x="${xAt(rows.length - 1)}" y="${H - 8}" text-anchor="end" fill="#718096" font-size="11" class="mono">${rows[rows.length - 1].date.slice(2)}</text>`;
    }

    document.getElementById("main-chart-legend").innerHTML = `
      <span class="legend-item"><span class="legend-dot" style="background:var(--c-comp)"></span>综合拥挤度（左轴 %）</span>
      <span class="legend-item"><span class="legend-dot" style="background:var(--c-price)"></span>${overlayLabel}（右轴）</span>
      <span class="legend-item"><span class="legend-dot" style="background:#fdeceb;border:1px solid #f3b4af"></span>过热 ≥80%</span>
      <span class="legend-item"><span class="legend-dot" style="background:#e6f5f3;border:1px solid #a7dfd6"></span>偏冷 ≤35%</span>
    `;

    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = `
      <rect x="${pad.l}" y="${yLeft(100)}" width="${cw}" height="${yLeft(80) - yLeft(100)}" fill="#fdeceb" opacity="0.55" />
      <rect x="${pad.l}" y="${yLeft(35)}" width="${cw}" height="${yLeft(0) - yLeft(35)}" fill="#e6f5f3" opacity="0.55" />
      ${gridSvg}
      ${rightSvg}
      ${xSvg}
      <path d="${buildPath(ovPts)}" fill="none" stroke="#111827" stroke-width="1.8" opacity="0.82" />
      <path d="${buildPath(compPts)}" fill="none" stroke="#1d4ed8" stroke-width="2.4" />
      <line id="main-vline" x1="0" y1="${pad.t}" x2="0" y2="${H - pad.b}" stroke="#94a3b8" stroke-dasharray="3,3" class="hidden" />
      <circle id="main-dot-c" cx="0" cy="0" r="4.5" fill="#1d4ed8" stroke="#fff" stroke-width="1.5" class="hidden" />
      <circle id="main-dot-p" cx="0" cy="0" r="4" fill="#111827" stroke="#fff" stroke-width="1.5" class="hidden" />
      <rect id="main-hit" x="${pad.l}" y="${pad.t}" width="${cw}" height="${ch}" fill="transparent" style="cursor:crosshair" />
    `;

    const hit = svg.querySelector("#main-hit");
    const vline = svg.querySelector("#main-vline");
    const dotC = svg.querySelector("#main-dot-c");
    const dotP = svg.querySelector("#main-dot-p");

    hit.onmousemove = (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * W;
      const idx = Math.max(0, Math.min(rows.length - 1, Math.round(((relX - pad.l) / cw) * (rows.length - 1))));
      const r = rows[idx];
      const cx = xAt(idx);
      const b = state.baseline;
      const cVal = r[scoreKey];
      const oVal = overlayVals[idx];

      vline.setAttribute("x1", cx);
      vline.setAttribute("x2", cx);
      vline.classList.remove("hidden");

      if (cVal !== null) {
        dotC.setAttribute("cx", cx);
        dotC.setAttribute("cy", yLeft(cVal));
        dotC.classList.remove("hidden");
      }
      if (oVal !== null) {
        dotP.setAttribute("cx", cx);
        dotP.setAttribute("cy", yRight(oVal));
        dotP.classList.remove("hidden");
      }

      const dTurn = b === "500" ? r.dim_turnover_500 : r.dim_turnover_250;
      const dFlow = b === "500" ? r.dim_flow_500 : r.dim_flow_250;
      const dVal = b === "500" ? r.dim_valuation_500 : r.dim_valuation_250;
      const dMv = b === "500" ? r.dim_momvol_500 : r.dim_momvol_250;

      tooltip.innerHTML = `
        <div class="tt-date mono">${r.date}</div>
        <div class="tt-row"><span>综合拥挤度 (${b}日)</span><strong class="mono">${fmt(cVal, 1, "%")}</strong></div>
        <div class="tt-row"><span>931157 收盘 / 涨跌</span><span class="mono">${fmt(r.close, 2)} (${fmtSigned(r.chg_pct, 2, "%")})</span></div>
        <div class="tt-row"><span>007751 净值</span><span class="mono">${fmt(r.nav_007751, 4)}</span></div>
        <div class="tt-row" style="margin-top:4px;border-top:1px solid rgba(255,255,255,0.14);padding-top:4px"><span>1. 交易成交占比分位</span><span class="mono">${fmt(dTurn, 1, "%")}</span></div>
        <div class="tt-row"><span>2. 资金与行业热度</span><span class="mono">${fmt(dFlow, 1, "%")}</span></div>
        <div class="tt-row"><span>3. 估值/ERP拥挤度</span><span class="mono">${fmt(dVal, 1, "%")}</span></div>
        <div class="tt-row"><span>4. 波动与斜率分位</span><span class="mono">${fmt(dMv, 1, "%")}</span></div>
      `;
      tooltip.classList.remove("hidden");
      const px = ev.clientX - rect.left;
      const leftPos = px > rect.width * 0.62 ? px - 235 : px + 14;
      tooltip.style.left = Math.max(8, leftPos) + "px";
      tooltip.style.top = "14px";
    };

    hit.onmouseleave = () => {
      vline.classList.add("hidden");
      dotC.classList.add("hidden");
      dotP.classList.add("hidden");
      tooltip.classList.add("hidden");
    };
  }

  function renderSubChart() {
    const svg = document.getElementById("sub-chart-svg");
    const tooltip = document.getElementById("sub-tooltip");
    const wrap = document.getElementById("sub-chart-wrap");
    const descEl = document.getElementById("sub-chart-desc");
    const rows = getFilteredSeries();
    if (!rows.length) return;

    const W = Math.max(640, wrap.clientWidth || 960);
    const H = 310;
    const pad = { l: 52, r: 52, t: 22, b: 30 };
    const cw = W - pad.l - pad.r;
    const ch = H - pad.t - pad.b;
    const b = state.baseline;

    let lines = [];
    let fixedRange = null;
    let unit = "%";

    if (state.subTab === "dims") {
      descEl.textContent = "同屏对比四维分位数变化（0–100%）：看清当前究竟是交易量能、资金热度、估值锚还是波动斜率在主导。";
      fixedRange = [0, 100];
      lines = [
        { label: "交易拥挤(35%)", color: "#2563eb", vals: rows.map((r) => (b === "500" ? r.dim_turnover_500 : r.dim_turnover_250)) },
        { label: "资金/行业(25%)", color: "#d97706", vals: rows.map((r) => (b === "500" ? r.dim_flow_500 : r.dim_flow_250)) },
        { label: "估值/ERP(25%)", color: "#dc2626", vals: rows.map((r) => (b === "500" ? r.dim_valuation_500 : r.dim_valuation_250)) },
        { label: "波动/斜率(15%)", color: "#7c3aed", vals: rows.map((r) => (b === "500" ? r.dim_momvol_500 : r.dim_momvol_250)) },
      ];
    } else if (state.subTab === "turnover") {
      descEl.textContent = "931157 日成交额占（中证全指 + 港股通总成交额）的真实比例，以及 20 日平滑趋势线。";
      lines = [
        { label: "单日成交占比(%)", color: "#93c5fd", vals: rows.map((r) => r.turnover_share_pct), width: 1.4 },
        { label: "20日均值占比(%)", color: "#1d4ed8", vals: rows.map((r) => r.turnover_share_ma20_pct), width: 2.4 },
        { label: "5日短周期均值(%)", color: "#d97706", vals: rows.map((r) => r.turnover_share_ma5_pct), width: 1.7 },
      ];
    } else if (state.subTab === "erp") {
      descEl.textContent = "盈利收益率利差 ERP = 100/PE − 10Y中债国债收益率（越低说明估值越拥挤）与 10 年期国债收益率走势。";
      lines = [
        { label: "ERP盈利利差(%)", color: "#059669", vals: rows.map((r) => r.erp_pct), width: 2.3 },
        { label: "10年期国债(%)", color: "#dc2626", vals: rows.map((r) => r.yield_10y), width: 1.8 },
      ];
    } else {
      descEl.textContent = "监控慢涨是否加速：60日均线乖离率（%）与 20/120日波动率比值（放大10倍便于同图阅读，10 = 1.0x，15 = 1.5x低波破坏警戒）。";
      unit = "";
      lines = [
        { label: "60日均线乖离率(%)", color: "#2563eb", vals: rows.map((r) => r.bias60_pct), width: 2.2 },
        { label: "波动率比值×10", color: "#7c3aed", vals: rows.map((r) => (r.vol_ratio !== null ? r.vol_ratio * 10 : null)), width: 2.0 },
      ];
    }

    let yMin, yMax;
    if (fixedRange) {
      [yMin, yMax] = fixedRange;
    } else {
      const allV = lines.flatMap((ln) => ln.vals.filter((v) => v !== null));
      yMin = Math.min(...allV);
      yMax = Math.max(...allV);
      const sp = yMax - yMin || 1;
      yMin -= sp * 0.1;
      yMax += sp * 0.1;
    }

    const xAt = (i) => pad.l + (rows.length === 1 ? cw / 2 : (i / (rows.length - 1)) * cw);
    const yAt = (v) => pad.t + ch - ((v - yMin) / (yMax - yMin)) * ch;

    let gridSvg = "";
    const steps = 4;
    for (let k = 0; k <= steps; k++) {
      const val = yMin + ((yMax - yMin) * k) / steps;
      const y = yAt(val);
      gridSvg += `
        <line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="#eceff4" />
        <text x="${pad.l - 8}" y="${y + 4}" text-anchor="end" fill="#718096" font-size="11" class="mono">${val.toFixed(fixedRange ? 0 : 2)}${unit}</text>`;
    }

    const xStep = Math.max(1, Math.floor(rows.length / 6));
    let xSvg = "";
    for (let i = 0; i < rows.length; i += xStep) {
      xSvg += `<text x="${xAt(i)}" y="${H - 8}" text-anchor="middle" fill="#718096" font-size="11" class="mono">${rows[i].date.slice(2)}</text>`;
    }

    const pathsSvg = lines
      .map((ln) => {
        const pts = ln.vals.map((v, i) => (v === null ? null : [xAt(i), yAt(v)]));
        return `<path d="${buildPath(pts)}" fill="none" stroke="${ln.color}" stroke-width="${ln.width || 2}" />`;
      })
      .join("");

    // Inline top-left SVG legend
    let legX = pad.l;
    const legSvg = lines
      .map((ln) => {
        const item = `<g transform="translate(${legX}, 6)">
          <rect width="10" height="10" rx="2" fill="${ln.color}" />
          <text x="14" y="9" font-size="11.5" fill="#4a5568">${ln.label}</text>
        </g>`;
        legX += ln.label.length * 10 + 36;
        return item;
      })
      .join("");

    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = `
      ${gridSvg}
      ${xSvg}
      ${pathsSvg}
      ${legSvg}
      <line id="sub-vline" x1="0" y1="${pad.t}" x2="0" y2="${H - pad.b}" stroke="#94a3b8" stroke-dasharray="3,3" class="hidden" />
      <rect id="sub-hit" x="${pad.l}" y="${pad.t}" width="${cw}" height="${ch}" fill="transparent" style="cursor:crosshair" />
    `;

    const hit = svg.querySelector("#sub-hit");
    const vline = svg.querySelector("#sub-vline");
    hit.onmousemove = (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * W;
      const idx = Math.max(0, Math.min(rows.length - 1, Math.round(((relX - pad.l) / cw) * (rows.length - 1))));
      const r = rows[idx];
      const cx = xAt(idx);
      vline.setAttribute("x1", cx);
      vline.setAttribute("x2", cx);
      vline.classList.remove("hidden");

      const body = lines
        .map((ln) => {
          const val = ln.vals[idx];
          const display =
            state.subTab === "momvol" && ln.label.includes("波动率")
              ? fmt(val !== null ? val / 10 : null, 2, "x")
              : fmt(val, fixedRange ? 1 : 2, fixedRange ? "%" : unit);
          return `<div class="tt-row"><span style="color:${ln.color}">● ${ln.label}</span><strong class="mono">${display}</strong></div>`;
        })
        .join("");

      tooltip.innerHTML = `<div class="tt-date mono">${r.date}</div>${body}`;
      tooltip.classList.remove("hidden");
      const px = ev.clientX - rect.left;
      const leftPos = px > rect.width * 0.62 ? px - 235 : px + 14;
      tooltip.style.left = Math.max(8, leftPos) + "px";
      tooltip.style.top = "14px";
    };
    hit.onmouseleave = () => {
      vline.classList.add("hidden");
      tooltip.classList.add("hidden");
    };
  }

  function bindControls() {
    document.querySelectorAll("#baseline-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#baseline-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.baseline = btn.dataset.baseline;
        renderAll();
      });
    });
    document.querySelectorAll("#range-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#range-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.range = btn.dataset.range;
        renderMainChart();
        renderSubChart();
      });
    });
    document.querySelectorAll("#overlay-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#overlay-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.overlay = btn.dataset.overlay;
        renderMainChart();
      });
    });
    document.querySelectorAll("#sub-tab-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#sub-tab-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.subTab = btn.dataset.tab;
        renderSubChart();
      });
    });
    window.addEventListener("resize", () => {
      renderMainChart();
      renderSubChart();
    });
  }

  function renderAll() {
    renderMeta();
    renderHeroAndDiagnosis();
    renderDimCards();
    renderMainChart();
    renderSubChart();
    renderSectorTableAndSideCards();
  }

  bindControls();
  renderAll();
})();
