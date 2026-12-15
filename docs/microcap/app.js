(function () {
  "use strict";

  const DATA = window.__MICROCAP_CROWDING_DATA__;
  if (!DATA) {
    document.body.innerHTML =
      '<div style="padding:40px;font-family:sans-serif">未检测到 <code>dashboard_data.js</code>，请先运行 <code>python scripts/fetch_microcap.py</code>。</div>';
    return;
  }

  const state = {
    baseline: "250", // "250" | "500"
    range: "250",    // "60" | "120" | "250" | "all"
    overlay: "close",// "close" | "rel" | "private_nav" | "private_alpha"
    subTab: "dims",  // "dims" | "tiers" | "liquidity" | "spread"
  };

  function isLocalHost() {
    const proto = window.location.protocol;
    const host = window.location.hostname;
    return proto === "file:" || host === "localhost" || host === "127.0.0.1";
  }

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
    return base.slice(-parseInt(state.range, 10));
  }

  function renderMeta() {
    const m = DATA.meta;
    const l = DATA.latest;
    const chips = [
      { k: "中证2000 (932000)", v: `${m.latest_index_date}`, sub: `${fmt(l.close_2000, 2)} (${fmtSigned(l.chg_2000_pct, 2, "%")})`, cls: dirClass(l.chg_2000_pct) },
      { k: "尾部微盘占比 (全A)", v: `${fmt(l.tail_share_pct, 2, "%")}`, sub: `20日均 ${fmt(l.tail_share_ma20_pct, 2, "%")}`, cls: "" },
      { k: "有效历史样本", v: `${m.valid_days_250} 交易日`, sub: `${m.history_start} 起`, cls: "" },
      { k: "最近同步（北京时间）", v: m.generated_at_cst, sub: `两融截至 ${m.latest_margin_date || "--"}`, cls: "" },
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
          <div class="k">中证2000 近5日</div>
          <div class="v mono ${dirClass(l.index_5d_chg_pct)}">${fmtSigned(l.index_5d_chg_pct, 2, "%")}</div>
        </div>
        <div class="mini-stat">
          <div class="k">中证2000 近20日</div>
          <div class="v mono ${dirClass(l.index_20d_chg_pct)}">${fmtSigned(l.index_20d_chg_pct, 2, "%")}</div>
        </div>
        <div class="mini-stat">
          <div class="k">小微盘/中证800成交比</div>
          <div class="v mono">${fmt(l.small_to_large_ratio, 2, "x")}</div>
        </div>
      </div>
    `;

    const d = DATA.diagnosis;
    document.getElementById("diagnosis-card").innerHTML = `
      <div class="diag-header">
        <span class="pill pill-${d.state_key}">微盘状态诊断</span>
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
    const cards = [
      {
        name: "1. 交易与尾部拥挤",
        weight: "权重 35%",
        score: b === "500" ? l.dim_turnover_500 : l.dim_turnover_250,
        rows: [
          ["尾部微盘占全A", fmt(l.tail_share_pct, 2, "%")],
          ["中证2000占全A", fmt(l.csi2000_share_pct, 2, "%")],
          ["合并小微盘20日均值", fmt(l.small_micro_share_ma20_pct, 2, "%")],
          ["5日短周期敏感分位", fmt(l.dim_turnover_short_250, 1, "%")],
        ],
      },
      {
        name: "2. 流动性脆弱度",
        weight: "权重 25%",
        score: b === "500" ? l.dim_liquidity_500 : l.dim_liquidity_250,
        rows: [
          ["20日相对Amihud冲击", fmt(l.rel_amihud_ma20, 2, "x")],
          ["全A成交水位分位", fmt(l.mkt_turnover_pct_250, 1, "%")],
          ["全A 20日均成交额", fmt(l.turnover_all_ma20_yi, 0, " 亿")],
          ["下跌单边Amihud(20日)", fmt(l.down_amihud_ma20, 3)],
        ],
      },
      {
        name: "3. 大小盘剪刀差",
        weight: "权重 25%",
        score: b === "500" ? l.dim_spread_500 : l.dim_spread_250,
        rows: [
          ["2000/沪深300 60日乖离", fmtSigned(l.rel_hs300_bias60_pct, 2, "%")],
          ["2000/中证1000 60日乖离", fmtSigned(l.rel_1000_bias60_pct, 2, "%")],
          ["中证2000当日成交", fmt(l.turnover_2000_yi, 0, " 亿")],
          ["尾部微盘当日成交", fmt(l.turnover_tail_yi, 0, " 亿")],
        ],
      },
      {
        name: "4. 杠杆与波动加速",
        weight: "权重 15%",
        score: b === "500" ? l.dim_sentvol_500 : l.dim_sentvol_250,
        rows: [
          ["融资买入占全A", fmt(l.margin_ratio_pct, 2, "%")],
          ["全市场融资余额", fmt(l.rzye_yi, 0, " 亿")],
          ["20日日波动率", fmt(l.vol20_pct, 2, "%")],
          ["波动率比值 (20/120日)", fmt(l.vol_ratio, 2, "x")],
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

  function renderPrivateOverlay() {
    const ov = window.__MICROCAP_PRIVATE_OVERLAY__;
    const sec = document.getElementById("private-overlay-section");
    const btnNav = document.getElementById("btn-ov-pnav");
    const btnAlpha = document.getElementById("btn-ov-palpha");

    if (!isLocalHost() || !ov) {
      sec.classList.add("hidden");
      btnNav.classList.add("hidden");
      btnAlpha.classList.add("hidden");
      return;
    }

    btnNav.classList.remove("hidden");
    btnAlpha.classList.remove("hidden");
    sec.classList.remove("hidden");

    const st = ov.alpha_status || { key: "mid", label: "跟踪中" };
    sec.innerHTML = `
      <div class="section-head" style="margin-bottom:4px">
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <h2>${ov.display_label} · 相对微盘超额 Alpha 联动</h2>
            <span class="pill pill-${st.key}">${st.label}</span>
          </div>
          <p class="section-sub">仅在本地私有环境动态加载（已加入 .gitignore，永不上传至公开仓库）。上方主图已解锁叠加“本地持仓净值 / 超额 Alpha”。</p>
        </div>
      </div>
      <div class="private-grid">
        <div class="kv-box">
          <div class="k">最新净值 (${ov.latest_date})</div>
          <div class="v mono">${fmt(ov.latest_nav, 4)}</div>
          <div class="sub mono ${dirClass(ov.latest_pct)}">日涨跌 ${fmtSigned(ov.latest_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">近5日收益 vs 2000</div>
          <div class="v mono ${dirClass(ov.fund_5d_pct)}">${fmtSigned(ov.fund_5d_pct, 2, "%")}</div>
          <div class="sub mono">超额 ${fmtSigned(ov.alpha_5d_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">近20日超额 Alpha</div>
          <div class="v mono ${dirClass(ov.alpha_20d_pct)}">${fmtSigned(ov.alpha_20d_pct, 2, "%")}</div>
          <div class="sub mono">基金 ${fmtSigned(ov.fund_20d_pct, 2, "%")} / 2000 ${fmtSigned(ov.bench_20d_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">近60日超额 Alpha</div>
          <div class="v mono ${dirClass(ov.alpha_60d_pct)}">${fmtSigned(ov.alpha_60d_pct, 2, "%")}</div>
          <div class="sub mono">基金 ${fmtSigned(ov.fund_60d_pct, 2, "%")} / 2000 ${fmtSigned(ov.bench_60d_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">量化内卷检查</div>
          <div class="v" style="font-size:14.5px;margin-top:4px">${st.label}</div>
          <div class="sub">高拥挤 + 超额转负需提高警惕</div>
        </div>
      </div>
    `;
  }

  function renderTierAndSideCards() {
    document.getElementById("tier-tbody").innerHTML = (DATA.size_tiers || [])
      .map((t) => {
        const reg = regimeOf(t.pct_250);
        return `
        <tr>
          <td><strong>${t.name}</strong></td>
          <td style="color:var(--ink-secondary);font-size:12px">${t.scope} (${t.cons_label})</td>
          <td class="num mono">${fmt(t.turnover_yi, 1, " 亿")}</td>
          <td class="num mono" style="font-weight:700">${fmt(t.share_pct, 2, "%")}</td>
          <td class="num mono">${fmt(t.share_ma20_pct, 2, "%")}</td>
          <td class="num mono" style="font-weight:700;color:${reg.color}">${fmt(t.pct_250, 1, "%")}</td>
          <td class="num mono ${dirClass(t.delta_5d)}">${fmtSigned(t.delta_5d, 1)}</td>
          <td><span class="pill pill-${reg.key}">${reg.label}</span></td>
        </tr>`;
      })
      .join("");

    const l = DATA.latest;
    document.getElementById("liquidity-card").innerHTML = `
      <h2 style="margin:0;font-size:16px">微盘流动性与杠杆温度计</h2>
      <p class="section-sub">区分“交易拥挤”与“流动性真空踩踏”</p>
      <div class="kv-grid">
        <div class="kv-box">
          <div class="k">全A成交水位分位</div>
          <div class="v mono">${fmt(l.mkt_turnover_pct_250, 1, "%")}</div>
          <div class="sub mono">当日 ${fmt(l.turnover_all_yi, 0, " 亿")} / 20日均 ${fmt(l.turnover_all_ma20_yi, 0, " 亿")}</div>
        </div>
        <div class="kv-box">
          <div class="k">20日相对Amihud冲击</div>
          <div class="v mono">${fmt(l.rel_amihud_ma20, 2, "x")}</div>
          <div class="sub">中证2000相对全A弹性</div>
        </div>
        <div class="kv-box">
          <div class="k">融资买入占全A</div>
          <div class="v mono">${fmt(l.margin_ratio_pct, 2, "%")}</div>
          <div class="sub mono">20日均 ${fmt(l.margin_ratio_ma20_pct, 2, "%")}</div>
        </div>
        <div class="kv-box">
          <div class="k">全市场融资余额</div>
          <div class="v mono">${fmt(l.rzye_yi, 0, " 亿")}</div>
          <div class="sub mono">买入额 ${fmt(l.rzmre_yi, 0, " 亿")}</div>
        </div>
      </div>
    `;

    const rec = (l.recent_days || []).slice().reverse();
    document.getElementById("recent-index-card").innerHTML = `
      <h2 style="margin:0;font-size:16px">近 8 个交易日微盘结构轨迹</h2>
      <p class="section-sub">跟踪尾部微盘成交占比与综合拥挤度逐日变化</p>
      <div class="table-wrap" style="margin-top:8px">
        <table class="data-table">
          <thead>
            <tr><th>日期</th><th class="num">中证2000</th><th class="num">尾部占比</th><th class="num">综合拥挤度</th></tr>
          </thead>
          <tbody>
            ${rec
              .map(
                (r) => `
              <tr>
                <td class="mono">${r.date}</td>
                <td class="num mono ${dirClass(r.chg_2000_pct)}">${fmt(r.close_2000, 1)} (${fmtSigned(r.chg_2000_pct, 2, "%")})</td>
                <td class="num mono">${fmt(r.tail_share_pct, 2, "%")}</td>
                <td class="num mono" style="font-weight:700">${fmt(r.composite_250, 1, "%")}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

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

    const ovData = window.__MICROCAP_PRIVATE_OVERLAY__;
    const ovMap = {};
    if (ovData && Array.isArray(ovData.series)) {
      for (const item of ovData.series) ovMap[item.date] = item;
    }

    let overlayLabel = "中证2000 收盘点位";
    let overlayVals = [];
    if (state.overlay === "close") {
      overlayLabel = "中证2000 指数点位";
      overlayVals = rows.map((r) => r.close_2000);
    } else if (state.overlay === "rel") {
      overlayLabel = "中证2000 ÷ 沪深300 相对强弱（起点=100）";
      let baseRatio = null;
      overlayVals = rows.map((r) => {
        if (!r.close_2000 || !r.close_300) return null;
        const ratio = r.close_2000 / r.close_300;
        if (baseRatio === null) baseRatio = ratio;
        return (ratio / baseRatio) * 100.0;
      });
    } else if (state.overlay === "private_nav" && isLocalHost() && ovData) {
      overlayLabel = `${ovData.display_label} 单位净值`;
      overlayVals = rows.map((r) => (ovMap[r.date] ? ovMap[r.date].nav : null));
    } else if (state.overlay === "private_alpha" && isLocalHost() && ovData) {
      overlayLabel = `${ovData.display_label} 相对中证2000超额曲线`;
      overlayVals = rows.map((r) => (ovMap[r.date] ? ovMap[r.date].alpha_idx : null));
    } else {
      overlayLabel = "中证2000 指数点位";
      overlayVals = rows.map((r) => r.close_2000);
    }

    const validOv = overlayVals.filter((v) => v !== null);
    let ovMin = validOv.length ? Math.min(...validOv) : 0;
    let ovMax = validOv.length ? Math.max(...validOv) : 100;
    const ovSpan = ovMax - ovMin || 1;
    ovMin -= ovSpan * 0.08;
    ovMax += ovSpan * 0.08;

    const xAt = (i) => pad.l + (rows.length === 1 ? cw / 2 : (i / (rows.length - 1)) * cw);
    const yLeft = (v) => pad.t + ch - (v / 100) * ch;
    const yRight = (v) => pad.t + ch - ((v - ovMin) / (ovMax - ovMin)) * ch;

    const compPts = scores.map((v, i) => (v === null ? null : [xAt(i), yLeft(v)]));
    const ovPts = overlayVals.map((v, i) => (v === null ? null : [xAt(i), yRight(v)]));

    const yTicks = [0, 20, 35, 50, 65, 80, 100];
    const gridSvg = yTicks
      .map((t) => {
        const y = yLeft(t);
        return `
          <line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="${t === 80 ? "#f3b4af" : t === 35 ? "#a7dfd6" : "#eceff4"}" stroke-dasharray="${t === 80 || t === 35 ? "4,4" : ""}" />
          <text x="${pad.l - 8}" y="${y + 4}" text-anchor="end" fill="#718096" font-size="11" class="mono">${t}%</text>`;
      })
      .join("");

    let rightSvg = "";
    for (let k = 0; k <= 4; k++) {
      const val = ovMin + ((ovMax - ovMin) * k) / 4;
      const y = yRight(val);
      const label = state.overlay === "private_nav" ? val.toFixed(3) : val.toFixed(state.overlay === "close" ? 0 : 1);
      rightSvg += `<text x="${W - pad.r + 8}" y="${y + 4}" text-anchor="start" fill="#4a5568" font-size="11" class="mono">${label}</text>`;
    }

    const xStep = Math.max(1, Math.floor(rows.length / 6));
    let xSvg = "";
    for (let i = 0; i < rows.length; i += xStep) {
      xSvg += `<text x="${xAt(i)}" y="${H - 8}" text-anchor="middle" fill="#718096" font-size="11" class="mono">${rows[i].date.slice(2)}</text>`;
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
      const dLiq = b === "500" ? r.dim_liquidity_500 : r.dim_liquidity_250;
      const dSpr = b === "500" ? r.dim_spread_500 : r.dim_spread_250;
      const dSv = b === "500" ? r.dim_sentvol_500 : r.dim_sentvol_250;

      let privHtml = "";
      if (isLocalHost() && ovMap[r.date]) {
        const pv = ovMap[r.date];
        privHtml = `<div class="tt-row"><span>本地净值 / 20日超额</span><span class="mono">${fmt(pv.nav, 4)} (${fmtSigned(pv.alpha_20d_pct, 2, "%")})</span></div>`;
      }

      tooltip.innerHTML = `
        <div class="tt-date mono">${r.date}</div>
        <div class="tt-row"><span>综合拥挤度 (${b}日)</span><strong class="mono">${fmt(cVal, 1, "%")}</strong></div>
        <div class="tt-row"><span>中证2000 / 涨跌</span><span class="mono">${fmt(r.close_2000, 2)} (${fmtSigned(r.chg_2000_pct, 2, "%")})</span></div>
        <div class="tt-row"><span>尾部微盘占全A</span><span class="mono">${fmt(r.tail_share_pct, 2, "%")}</span></div>
        ${privHtml}
        <div class="tt-row" style="margin-top:4px;border-top:1px solid rgba(255,255,255,0.14);padding-top:4px"><span>1. 交易与尾部拥挤</span><span class="mono">${fmt(dTurn, 1, "%")}</span></div>
        <div class="tt-row"><span>2. 流动性脆弱度</span><span class="mono">${fmt(dLiq, 1, "%")}</span></div>
        <div class="tt-row"><span>3. 大小盘剪刀差</span><span class="mono">${fmt(dSpr, 1, "%")}</span></div>
        <div class="tt-row"><span>4. 杠杆与波动加速</span><span class="mono">${fmt(dSv, 1, "%")}</span></div>
      `;
      tooltip.classList.remove("hidden");
      const px = ev.clientX - rect.left;
      const leftPos = px > rect.width * 0.62 ? px - 245 : px + 14;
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
    const pad = { l: 54, r: 52, t: 22, b: 30 };
    const cw = W - pad.l - pad.r;
    const ch = H - pad.t - pad.b;
    const b = state.baseline;

    let lines = [];
    let fixedRange = null;
    let unit = "%";

    if (state.subTab === "dims") {
      descEl.textContent = "同屏对比四维分位数变化（0–100%）：看清当前究竟是交易拥挤、流动性脆弱、剪刀差偏离还是杠杆波动主导。";
      fixedRange = [0, 100];
      lines = [
        { label: "交易/尾部(35%)", color: "#2563eb", vals: rows.map((r) => (b === "500" ? r.dim_turnover_500 : r.dim_turnover_250)) },
        { label: "流动性脆弱(25%)", color: "#d97706", vals: rows.map((r) => (b === "500" ? r.dim_liquidity_500 : r.dim_liquidity_250)) },
        { label: "大小盘剪刀差(25%)", color: "#dc2626", vals: rows.map((r) => (b === "500" ? r.dim_spread_500 : r.dim_spread_250)) },
        { label: "杠杆/波动(15%)", color: "#7c3aed", vals: rows.map((r) => (b === "500" ? r.dim_sentvol_500 : r.dim_sentvol_250)) },
      ];
    } else if (state.subTab === "tiers") {
      descEl.textContent = "尾部微盘池（第3801名之外）、中证2000（932000）以及合并小微盘占全A总成交额的 20 日平滑比例。";
      lines = [
        { label: "合并小微盘20日(%)", color: "#1d4ed8", vals: rows.map((r) => r.small_micro_share_ma20_pct), width: 2.3 },
        { label: "尾部微盘20日(%)", color: "#dc2626", vals: rows.map((r) => r.tail_share_ma20_pct), width: 2.2 },
        { label: "中证2000 20日(%)", color: "#059669", vals: rows.map((r) => r.csi2000_share_ma20_pct), width: 1.9 },
      ];
    } else if (state.subTab === "liquidity") {
      descEl.textContent = "20日相对Amihud冲击倍数（越高代表小微盘承接越差）与全A 20日均成交额（单位：万亿，便于同图对比）。";
      unit = "";
      lines = [
        { label: "相对Amihud冲击(x)", color: "#d97706", vals: rows.map((r) => r.rel_amihud_ma20), width: 2.3 },
        { label: "全A 20日均成交(万亿)", color: "#2563eb", vals: rows.map((r) => (r.turnover_all_ma20_yi !== null ? r.turnover_all_ma20_yi / 10000 : null)), width: 2.1 },
      ];
    } else {
      descEl.textContent = "中证2000/沪深300 60日乖离率（%）与全市场融资买入额占全A比例 20日均值（%）。";
      lines = [
        { label: "2000/300 60日乖离(%)", color: "#dc2626", vals: rows.map((r) => r.rel_hs300_bias60_pct), width: 2.2 },
        { label: "融资买入占全A 20日(%)", color: "#7c3aed", vals: rows.map((r) => r.margin_ratio_ma20_pct), width: 2.0 },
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
    for (let k = 0; k <= 4; k++) {
      const val = yMin + ((yMax - yMin) * k) / 4;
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
        .map((ln) => `<div class="tt-row"><span style="color:${ln.color}">● ${ln.label}</span><strong class="mono">${fmt(ln.vals[idx], fixedRange ? 1 : 2, fixedRange ? "%" : unit)}</strong></div>`)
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
    renderPrivateOverlay();
    renderMainChart();
    renderSubChart();
    renderTierAndSideCards();
  }

  function init() {
    bindControls();
    renderAll();
    if (isLocalHost()) {
      const s = document.createElement("script");
      s.src = "./private_overlay.js";
      s.onload = () => {
        renderPrivateOverlay();
        renderMainChart();
      };
      s.onerror = () => {
        // Local private overlay is optional; ignore silently if absent.
      };
      document.body.appendChild(s);
    }
  }

  init();
})();
