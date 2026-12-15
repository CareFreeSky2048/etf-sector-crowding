#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小微盘拥挤度与流动性监控引擎（基于全A市值分层与公开指数代理）

核心维度（每维 0-100 经验分位数）：
1. 交易与尾部微盘拥挤度 (35%):
   - 尾部微盘池 (中证全指 - 中证800 - 中证1000 - 中证2000) 成交占比 20日均值分位 (50%)
   - 中证2000 (932000) 成交占比 20日均值分位 (50%)
2. 流动性脆弱度与冲击成本 (25%):
   - 20日滚动相对 Amihud 冲击成本 (中证2000 vs 中证全指) 分位 (45%)
   - 全A缩量脆弱度 (100 - 中证全指20日均成交额分位) (35%)
   - 下跌单边 Amihud 砸盘冲击成本分位 (20%)
3. 大小盘剪刀差与筹码偏离 (25%):
   - 中证2000 / 沪深300 相对强弱 60日均线乖离率分位 (65%)
   - 中证2000 / 中证1000 相对强弱 60日均线乖离率分位 (35%)
4. 杠杆情绪与波动加速 (15%):
   - 全市场融资买入额占全A成交额比例 20日均值分位 (50%)
   - 波动率比值 (20日波动率 / 120日波动率) 分位 (50%)

说明：若本地存在被 .gitignore 忽略的 config/microcap.local.json，将额外在本地生成
docs/microcap/private_overlay.js，用于在本地离线页面中叠加私密持仓净值与超额 Alpha。
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "microcap.json"
DATA_DIR = ROOT / "data" / "microcap"
RAW_DIR = DATA_DIR / "raw"
PRIVATE_DIR = DATA_DIR / "private"
DOCS_DIR = ROOT / "docs" / "microcap"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def make_session(proxy: str = "", no_system_proxy: bool = False) -> requests.Session:
    s = requests.Session()
    if proxy:
        s.trust_env = False
        s.proxies = {"http": proxy, "https": proxy}
    elif no_system_proxy:
        s.trust_env = False
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def http_get_json(
    session: requests.Session,
    url: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    retries: int = 3,
    timeout: int = 20,
) -> Any:
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, params=params, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * attempt)
    raise RuntimeError(f"GET {url} failed after {retries} retries: {last_err}")


def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def fmt_date_ymd(raw: str) -> str:
    s = str(raw).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s


def safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        x = float(val)
        if math.isnan(x) or math.isinf(x):
            return None
        return x
    except (TypeError, ValueError):
        return None


def round_opt(val: Optional[float], ndigits: int = 2) -> Optional[float]:
    if val is None:
        return None
    return round(val, ndigits)


# ------------------------- Data Fetchers -------------------------


def fetch_csi_index_perf(
    session: requests.Session, index_code: str, start_ymd: str, end_ymd: str
) -> List[Dict[str, Any]]:
    url = "https://www.csindex.com.cn/csindex-home/perf/index-perf"
    payload = http_get_json(
        session,
        url,
        params={
            "indexCode": index_code,
            "startDate": start_ymd.replace("-", ""),
            "endDate": end_ymd.replace("-", ""),
        },
        headers={"Referer": "https://www.csindex.com.cn/"},
    )
    rows = payload.get("data") or []
    out: Dict[str, Dict[str, Any]] = {}
    for item in rows:
        d = fmt_date_ymd(item.get("tradeDate", ""))
        close = safe_float(item.get("close"))
        if not d or close is None:
            continue
        out[d] = {
            "date": d,
            "close": close,
            "change_pct": safe_float(item.get("changePct")),
            "turnover_yi": safe_float(item.get("tradingValue")),
            "cons_num": safe_float(item.get("consNumber")),
            "pe": safe_float(item.get("peg")),
        }
    return [out[k] for k in sorted(out.keys())]


def fetch_margin_rzrq(session: requests.Session, max_pages: int = 3) -> List[Dict[str, Any]]:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    records: Dict[str, Dict[str, Any]] = {}
    for page in range(1, max_pages + 1):
        payload = http_get_json(
            session,
            url,
            params={
                "reportName": "RPTA_RZRQ_LSHJ",
                "columns": "DIM_DATE,RZYE,RZMRE,RZJME",
                "sortColumns": "DIM_DATE",
                "sortTypes": "-1",
                "pageSize": "500",
                "pageNumber": str(page),
            },
        )
        data = (payload.get("result") or {}).get("data") or []
        if not data:
            break
        for row in data:
            d = fmt_date_ymd(row.get("DIM_DATE", ""))
            rzye = safe_float(row.get("RZYE"))
            rzmre = safe_float(row.get("RZMRE"))
            rzjme = safe_float(row.get("RZJME"))
            if not d or rzmre is None:
                continue
            records[d] = {
                "date": d,
                "rzye_yi": round(rzye / 1e8, 2) if rzye is not None else None,
                "rzmre_yi": round(rzmre / 1e8, 2),
                "rzjme_yi": round(rzjme / 1e8, 2) if rzjme is not None else None,
            }
        if len(data) < 500:
            break
    return [records[k] for k in sorted(records.keys())]


def fetch_danjuan_fund_nav(
    session: requests.Session, fund_code: str, max_pages: int = 8
) -> List[Dict[str, Any]]:
    url = f"https://danjuanfunds.com/djapi/fund/nav/history/{fund_code}"
    records: Dict[str, Dict[str, Any]] = {}
    for page in range(1, max_pages + 1):
        payload = http_get_json(
            session,
            url,
            params={"size": "100", "page": str(page)},
            headers={"Referer": f"https://danjuanfunds.com/funding/{fund_code}"},
        )
        items = (payload.get("data") or {}).get("items") or []
        if not items:
            break
        for it in items:
            d = fmt_date_ymd(it.get("date", ""))
            nav = safe_float(it.get("nav"))
            pct = safe_float(it.get("percentage"))
            if d and nav is not None:
                records[d] = {"date": d, "nav": nav, "pct": pct}
        if len(items) < 100:
            break
        time.sleep(0.15)
    dates = sorted(records.keys())
    for idx in range(1, len(dates)):
        cur = records[dates[idx]]
        prev = records[dates[idx - 1]]
        if cur["pct"] is None and prev["nav"]:
            cur["pct"] = round((cur["nav"] / prev["nav"] - 1.0) * 100.0, 2)
    return [records[d] for d in dates]


# ------------------------- Math Helpers -------------------------


def rolling_mean(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(values)
    for i in range(len(values)):
        if i + 1 < window:
            continue
        seg = values[i - window + 1 : i + 1]
        if any(v is None for v in seg):
            continue
        out[i] = sum(seg) / window  # type: ignore[arg-type]
    return out


def rolling_std(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(values)
    for i in range(len(values)):
        if i + 1 < window:
            continue
        seg = values[i - window + 1 : i + 1]
        if any(v is None for v in seg):
            continue
        out[i] = statistics.stdev(seg)  # type: ignore[arg-type]
    return out


def rolling_percentile(
    values: List[Optional[float]], lookback: int, min_periods: int = 120
) -> List[Optional[float]]:
    """Average-rank empirical percentile (0-100), matching pandas.rolling(L).rank(pct=True)*100."""
    out: List[Optional[float]] = [None] * len(values)
    for i, cur in enumerate(values):
        if cur is None:
            continue
        start = max(0, i - lookback + 1)
        win = [v for v in values[start : i + 1] if v is not None]
        n = len(win)
        if n < min_periods:
            continue
        less = sum(1 for v in win if v < cur)
        equal = sum(1 for v in win if v == cur)
        avg_rank = less + (equal + 1) / 2.0
        out[i] = (avg_rank / n) * 100.0
    return out


def weighted_average(pairs: List[Tuple[Optional[float], float]]) -> Optional[float]:
    valid = [(v, w) for v, w in pairs if v is not None and w > 0]
    if not valid:
        return None
    w_sum = sum(w for _, w in valid)
    if w_sum <= 0:
        return None
    return sum(v * w for v, w in valid) / w_sum


def regime_info(score: Optional[float], thresholds: Dict[str, float]) -> Dict[str, str]:
    if score is None:
        return {"key": "na", "label": "数据不足"}
    if score >= thresholds["hot"]:
        return {"key": "hot", "label": "过热警戒"}
    if score >= thresholds["warm"]:
        return {"key": "warm", "label": "偏热"}
    if score <= thresholds["cold"]:
        return {"key": "cold", "label": "极度冷清"}
    if score <= thresholds["cool"]:
        return {"key": "cool", "label": "偏冷"}
    return {"key": "mid", "label": "中性"}


def build_diagnosis(
    latest: Dict[str, Any], recent_5d_chg: Optional[float]
) -> Dict[str, Any]:
    comp = latest.get("composite_250")
    t_pct = latest.get("dim_turnover_250")
    l_pct = latest.get("dim_liquidity_250")
    s_pct = latest.get("dim_spread_250")
    v_pct = latest.get("dim_sentvol_250")

    if comp is None:
        return {
            "state_key": "na",
            "headline": "样本不足，暂无法诊断",
            "summary": "历史数据尚未达到分位基线要求。",
            "bullets": [],
        }

    if l_pct is not None and l_pct >= 80 and recent_5d_chg is not None and recent_5d_chg <= -3.0:
        state_key = "hot"
        headline = "流动性踩踏警戒（防冲击成本失控）"
        summary = "微盘相对冲击成本与缩量脆弱度已升至高位，且近5日明显走弱，提示盘口承接力不足，需警惕负反馈与赎回踩踏。"
    elif comp >= 80 or (t_pct is not None and t_pct >= 80 and s_pct is not None and s_pct >= 70):
        state_key = "hot"
        headline = "高拥挤 + 剪刀差过热（左侧警戒）"
        summary = "尾部微盘与小盘成交占比处于高位，且相对大盘剪刀差已拉偏，小微盘策略容量偏挤，不宜盲目追高。"
    elif l_pct is not None and l_pct >= 75 and (t_pct is not None and t_pct < 55):
        state_key = "warm"
        headline = "缩量高脆（谨防抽血风险）"
        summary = "虽然小微盘成交占比不算拥挤，但全A整体成交水位偏弱或下跌冲击成本偏高，一旦大盘走弱或遭遇抛压，容易出现无量急跌。"
    elif comp <= 30 and (l_pct is not None and l_pct < 65):
        state_key = "cold"
        headline = "冷清低拥挤（高赔率窗口）"
        summary = "成交占比、大小盘剪刀差与波动率均处于历史偏冷低位，且流动性尚属稳健，微盘策略容量压力较低。"
    elif comp >= 65:
        state_key = "warm"
        headline = "综合偏热（控制追高节奏）"
        summary = "部分维度已升温至偏热区间，短期赔率较冷清期回落，建议密切跟踪全A成交水位与相对冲击成本变化。"
    else:
        state_key = "mid"
        headline = "中性平稳运行（结构健康）"
        summary = "小微盘交易拥挤度、流动性脆弱度与大小盘剪刀差整体处在历史中枢区间，未见明显容量挤压或流动性真空。"

    bullets = []
    if t_pct is not None:
        bullets.append(
            f"交易与尾部拥挤度 {t_pct:.1f}%（尾部微盘占全A {latest.get('tail_share_pct', 0):.2f}%，中证2000占全A {latest.get('csi2000_share_pct', 0):.2f}%）"
        )
    if l_pct is not None:
        bullets.append(
            f"流动性脆弱度 {l_pct:.1f}%（20日相对Amihud冲击 {latest.get('rel_amihud_ma20', 0):.2f}x，全A成交水位分位 {latest.get('mkt_turnover_pct_250', 0):.1f}%）"
        )
    if s_pct is not None:
        bullets.append(
            f"大小盘剪刀差 {s_pct:.1f}%（中证2000/沪深300 60日乖离 {latest.get('rel_hs300_bias60_pct', 0):+.2f}%，相对中证1000 {latest.get('rel_1000_bias60_pct', 0):+.2f}%）"
        )
    if v_pct is not None:
        bullets.append(
            f"杠杆与波动加速 {v_pct:.1f}%（融资买入占全A {latest.get('margin_ratio_pct', 0):.2f}%，20/120日波动率比值 {latest.get('vol_ratio', 0):.2f}x）"
        )

    return {
        "state_key": state_key,
        "headline": headline,
        "summary": summary,
        "bullets": bullets,
    }


# ------------------------- Main Pipeline -------------------------


def fetch_all_raw(
    cfg: Dict[str, Any], proxy: str = "", no_system_proxy: bool = False
) -> Dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = make_session(proxy=proxy, no_system_proxy=no_system_proxy)
    today = dt.date.today()
    start_date = (
        today - dt.timedelta(days=int(cfg["model"]["history_calendar_days"]))
    ).isoformat()
    end_date = today.isoformat()
    t = cfg["target"]

    print(f"[1/6] Fetching CSI {t['csi2000_code']} (中证2000) from {start_date} to {end_date} ...")
    idx_2000 = fetch_csi_index_perf(session, t["csi2000_code"], start_date, end_date)
    save_json(RAW_DIR / "csi_932000.json", idx_2000)

    print(f"[2/6] Fetching CSI {t['csi1000_code']} (中证1000) & {t['csi800_code']} (中证800) ...")
    idx_1000 = fetch_csi_index_perf(session, t["csi1000_code"], start_date, end_date)
    idx_800 = fetch_csi_index_perf(session, t["csi800_code"], start_date, end_date)
    save_json(RAW_DIR / "csi_000852.json", idx_1000)
    save_json(RAW_DIR / "csi_000906.json", idx_800)

    print(f"[3/6] Fetching CSI {t['csi_all_code']} (中证全指) & {t['hs300_code']} (沪深300) ...")
    idx_all = fetch_csi_index_perf(session, t["csi_all_code"], start_date, end_date)
    idx_300 = fetch_csi_index_perf(session, t["hs300_code"], start_date, end_date)
    save_json(RAW_DIR / "csi_000985.json", idx_all)
    save_json(RAW_DIR / "csi_000300.json", idx_300)

    print("[4/6] Fetching full-market margin trading (融资融券) ...")
    margin = fetch_margin_rzrq(session, max_pages=3)
    save_json(RAW_DIR / "margin_rzrq.json", margin)

    return {
        "idx_2000": idx_2000,
        "idx_1000": idx_1000,
        "idx_800": idx_800,
        "idx_all": idx_all,
        "idx_300": idx_300,
        "margin": margin,
    }


def load_all_raw() -> Dict[str, Any]:
    return {
        "idx_2000": load_json(RAW_DIR / "csi_932000.json"),
        "idx_1000": load_json(RAW_DIR / "csi_000852.json"),
        "idx_800": load_json(RAW_DIR / "csi_000906.json"),
        "idx_all": load_json(RAW_DIR / "csi_000985.json"),
        "idx_300": load_json(RAW_DIR / "csi_000300.json"),
        "margin": load_json(RAW_DIR / "margin_rzrq.json"),
    }


def compute_and_export(cfg: Dict[str, Any], raw: Dict[str, Any]) -> Dict[str, Any]:
    model = cfg["model"]
    w_main = int(model["rolling_window_main"])
    w_short = int(model["rolling_window_short"])
    L250 = int(model["baseline_250"])
    L500 = int(model["baseline_500"])
    dim_w = model["dimension_weights"]
    turn_w = model["turnover_subweights"]
    liq_w = model["liquidity_subweights"]
    spr_w = model["spread_subweights"]
    sv_w = model["sentiment_vol_subweights"]
    thresholds = model["thresholds"]

    map_2000 = {r["date"]: r for r in raw["idx_2000"]}
    map_1000 = {r["date"]: r for r in raw["idx_1000"]}
    map_800 = {r["date"]: r for r in raw["idx_800"]}
    map_all = {r["date"]: r for r in raw["idx_all"]}
    map_300 = {r["date"]: r for r in raw["idx_300"]}
    map_margin = {r["date"]: r for r in raw["margin"]}

    dates = sorted(
        set(map_2000.keys())
        & set(map_1000.keys())
        & set(map_800.keys())
        & set(map_all.keys())
        & set(map_300.keys())
    )
    if len(dates) < 180:
        raise RuntimeError(f"Insufficient aligned trading days: {len(dates)}")

    close_2000: List[Optional[float]] = []
    ret_2000: List[Optional[float]] = []
    abs_ret_2000: List[Optional[float]] = []
    down_amihud_2000: List[Optional[float]] = []
    abs_ret_all: List[Optional[float]] = []

    t_all_s: List[Optional[float]] = []
    t_800_s: List[Optional[float]] = []
    t_1000_s: List[Optional[float]] = []
    t_2000_s: List[Optional[float]] = []
    t_tail_s: List[Optional[float]] = []
    t_sm_s: List[Optional[float]] = []

    tail_share_s: List[Optional[float]] = []
    csi2000_share_s: List[Optional[float]] = []
    sm_share_s: List[Optional[float]] = []
    sm_to_large_s: List[Optional[float]] = []

    rel_hs300_s: List[Optional[float]] = []
    rel_1000_s: List[Optional[float]] = []

    rzye_s: List[Optional[float]] = []
    rzmre_s: List[Optional[float]] = []
    margin_ratio_s: List[Optional[float]] = []

    last_margin: Optional[Dict[str, Any]] = None
    latest_margin_date: Optional[str] = raw["margin"][-1]["date"] if raw["margin"] else None

    for i, d in enumerate(dates):
        r2 = map_2000[d]
        r1 = map_1000[d]
        r8 = map_800[d]
        ra = map_all[d]
        r3 = map_300[d]

        c2 = r2["close"]
        close_2000.append(c2)
        if i == 0 or close_2000[i - 1] is None or close_2000[i - 1] == 0:
            r2_pct = r2.get("change_pct")
        else:
            r2_pct = (c2 / close_2000[i - 1] - 1.0) * 100.0
        ret_2000.append(r2_pct)
        abs_ret_2000.append(abs(r2_pct) if r2_pct is not None else None)

        ra_pct = ra.get("change_pct")
        abs_ret_all.append(abs(ra_pct) if ra_pct is not None else None)

        ta = ra.get("turnover_yi")
        t8 = r8.get("turnover_yi")
        t1 = r1.get("turnover_yi")
        t2 = r2.get("turnover_yi")

        t_all_s.append(ta)
        t_800_s.append(t8)
        t_1000_s.append(t1)
        t_2000_s.append(t2)

        if ta is not None and ta > 0 and t8 is not None and t1 is not None and t2 is not None:
            t_tail = max(0.0, ta - t8 - t1 - t2)
            t_sm = max(0.0, ta - t8 - t1)
            t_tail_s.append(t_tail)
            t_sm_s.append(t_sm)
            tail_share_s.append(t_tail / ta * 100.0)
            csi2000_share_s.append(t2 / ta * 100.0)
            sm_share_s.append(t_sm / ta * 100.0)
            sm_to_large_s.append((t_sm / t8) if t8 > 0 else None)
        else:
            t_tail_s.append(None)
            t_sm_s.append(None)
            tail_share_s.append(None)
            csi2000_share_s.append(None)
            sm_share_s.append(None)
            sm_to_large_s.append(None)

        if r2_pct is not None and t2 is not None and t2 > 0:
            down_amihud_2000.append((max(0.0, -r2_pct) / t2) * 1000.0)
        else:
            down_amihud_2000.append(None)

        rel_hs300_s.append((c2 / r3["close"]) if r3["close"] else None)
        rel_1000_s.append((c2 / r1["close"]) if r1["close"] else None)

        if d in map_margin:
            last_margin = map_margin[d]
        if last_margin and last_margin.get("rzmre_yi") is not None and ta and ta > 0:
            rzye_s.append(last_margin.get("rzye_yi"))
            rzmre_s.append(last_margin["rzmre_yi"])
            margin_ratio_s.append(last_margin["rzmre_yi"] / ta * 100.0)
        else:
            rzye_s.append(None)
            rzmre_s.append(None)
            margin_ratio_s.append(None)

    # Dimension 1: Turnover share (tail micro-cap + CSI 2000)
    tail_ma20 = rolling_mean(tail_share_s, w_main)
    tail_ma5 = rolling_mean(tail_share_s, w_short)
    c2000_ma20 = rolling_mean(csi2000_share_s, w_main)
    c2000_ma5 = rolling_mean(csi2000_share_s, w_short)
    sm_ma20 = rolling_mean(sm_share_s, w_main)

    tail_p250 = rolling_percentile(tail_ma20, L250, min_periods=120)
    tail_p500 = rolling_percentile(tail_ma20, L500, min_periods=180)
    c2000_p250 = rolling_percentile(c2000_ma20, L250, min_periods=120)
    c2000_p500 = rolling_percentile(c2000_ma20, L500, min_periods=180)

    tail_s_p250 = rolling_percentile(tail_ma5, L250, min_periods=120)
    c2000_s_p250 = rolling_percentile(c2000_ma5, L250, min_periods=120)

    dim_turn_250: List[Optional[float]] = []
    dim_turn_500: List[Optional[float]] = []
    dim_turn_short_250: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_turn_250.append(
            weighted_average([(tail_p250[i], turn_w["tail_share"]), (c2000_p250[i], turn_w["csi2000_share"])])
        )
        dim_turn_500.append(
            weighted_average([(tail_p500[i], turn_w["tail_share"]), (c2000_p500[i], turn_w["csi2000_share"])])
        )
        dim_turn_short_250.append(
            weighted_average([(tail_s_p250[i], turn_w["tail_share"]), (c2000_s_p250[i], turn_w["csi2000_share"])])
        )

    # Dimension 2: Liquidity fragility & impact cost
    abs_r2_ma20 = rolling_mean(abs_ret_2000, w_main)
    t2_ma20 = rolling_mean(t_2000_s, w_main)
    abs_ra_ma20 = rolling_mean(abs_ret_all, w_main)
    ta_ma20 = rolling_mean(t_all_s, w_main)

    rel_amihud_ma20: List[Optional[float]] = [None] * len(dates)
    for i in range(len(dates)):
        if (
            abs_r2_ma20[i] is not None
            and t2_ma20[i]
            and abs_ra_ma20[i] is not None
            and ta_ma20[i]
        ):
            ami_2 = abs_r2_ma20[i] / t2_ma20[i]
            ami_a = abs_ra_ma20[i] / ta_ma20[i]
            if ami_a > 1e-8:
                rel_amihud_ma20[i] = ami_2 / ami_a

    rel_ami_p250 = rolling_percentile(rel_amihud_ma20, L250, min_periods=120)
    rel_ami_p500 = rolling_percentile(rel_amihud_ma20, L500, min_periods=180)

    mkt_turn_p250 = rolling_percentile(ta_ma20, L250, min_periods=120)
    mkt_turn_p500 = rolling_percentile(ta_ma20, L500, min_periods=180)
    mkt_dry_250 = [(100.0 - v) if v is not None else None for v in mkt_turn_p250]
    mkt_dry_500 = [(100.0 - v) if v is not None else None for v in mkt_turn_p500]

    down_ami_ma20 = rolling_mean(down_amihud_2000, w_main)
    down_ami_p250 = rolling_percentile(down_ami_ma20, L250, min_periods=120)
    down_ami_p500 = rolling_percentile(down_ami_ma20, L500, min_periods=180)

    dim_liq_250: List[Optional[float]] = []
    dim_liq_500: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_liq_250.append(
            weighted_average(
                [
                    (rel_ami_p250[i], liq_w["rel_amihud"]),
                    (mkt_dry_250[i], liq_w["mkt_dryness"]),
                    (down_ami_p250[i], liq_w["downside_amihud"]),
                ]
            )
        )
        dim_liq_500.append(
            weighted_average(
                [
                    (rel_ami_p500[i], liq_w["rel_amihud"]),
                    (mkt_dry_500[i], liq_w["mkt_dryness"]),
                    (down_ami_p500[i], liq_w["downside_amihud"]),
                ]
            )
        )

    # Dimension 3: Size spread (CSI2000/HS300 & CSI2000/CSI1000 60d bias)
    rel_hs300_ma60 = rolling_mean(rel_hs300_s, 60)
    rel_hs300_bias60 = [
        ((rel_hs300_s[i] / rel_hs300_ma60[i] - 1.0) * 100.0)
        if (rel_hs300_s[i] is not None and rel_hs300_ma60[i])
        else None
        for i in range(len(dates))
    ]
    rel_1000_ma60 = rolling_mean(rel_1000_s, 60)
    rel_1000_bias60 = [
        ((rel_1000_s[i] / rel_1000_ma60[i] - 1.0) * 100.0)
        if (rel_1000_s[i] is not None and rel_1000_ma60[i])
        else None
        for i in range(len(dates))
    ]

    rhs_p250 = rolling_percentile(rel_hs300_bias60, L250, min_periods=120)
    rhs_p500 = rolling_percentile(rel_hs300_bias60, L500, min_periods=180)
    r1k_p250 = rolling_percentile(rel_1000_bias60, L250, min_periods=120)
    r1k_p500 = rolling_percentile(rel_1000_bias60, L500, min_periods=180)

    dim_spread_250: List[Optional[float]] = []
    dim_spread_500: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_spread_250.append(
            weighted_average(
                [(rhs_p250[i], spr_w["rel_hs300_bias60"]), (r1k_p250[i], spr_w["rel_csi1000_bias60"])]
            )
        )
        dim_spread_500.append(
            weighted_average(
                [(rhs_p500[i], spr_w["rel_hs300_bias60"]), (r1k_p500[i], spr_w["rel_csi1000_bias60"])]
            )
        )

    # Dimension 4: Margin sentiment & Volatility acceleration
    margin_ma20 = rolling_mean(margin_ratio_s, w_main)
    margin_p250 = rolling_percentile(margin_ma20, L250, min_periods=120)
    margin_p500 = rolling_percentile(margin_ma20, L500, min_periods=180)

    vol20 = rolling_std(ret_2000, 20)
    vol120 = rolling_std(ret_2000, 120)
    vol_ratio = [
        (vol20[i] / vol120[i]) if (vol20[i] is not None and vol120[i] and vol120[i] > 0) else None
        for i in range(len(dates))
    ]
    vr_p250 = rolling_percentile(vol_ratio, L250, min_periods=120)
    vr_p500 = rolling_percentile(vol_ratio, L500, min_periods=180)

    dim_sv_250: List[Optional[float]] = []
    dim_sv_500: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_sv_250.append(
            weighted_average([(margin_p250[i], sv_w["margin_ratio"]), (vr_p250[i], sv_w["vol_ratio"])])
        )
        dim_sv_500.append(
            weighted_average([(margin_p500[i], sv_w["margin_ratio"]), (vr_p500[i], sv_w["vol_ratio"])])
        )

    # Composite score
    comp_250: List[Optional[float]] = []
    comp_500: List[Optional[float]] = []
    for i in range(len(dates)):
        comp_250.append(
            weighted_average(
                [
                    (dim_turn_250[i], dim_w["turnover"]),
                    (dim_liq_250[i], dim_w["liquidity"]),
                    (dim_spread_250[i], dim_w["spread"]),
                    (dim_sv_250[i], dim_w["sentiment_vol"]),
                ]
            )
        )
        comp_500.append(
            weighted_average(
                [
                    (dim_turn_500[i], dim_w["turnover"]),
                    (dim_liq_500[i], dim_w["liquidity"]),
                    (dim_spread_500[i], dim_w["spread"]),
                    (dim_sv_500[i], dim_w["sentiment_vol"]),
                ]
            )
        )

    # Also compute tier shares for CSI 800 & CSI 1000 for the size-tier table
    s800_s = [(t_800_s[i] / t_all_s[i] * 100.0) if (t_800_s[i] and t_all_s[i]) else None for i in range(len(dates))]
    s1000_s = [(t_1000_s[i] / t_all_s[i] * 100.0) if (t_1000_s[i] and t_all_s[i]) else None for i in range(len(dates))]
    s800_ma20 = rolling_mean(s800_s, w_main)
    s1000_ma20 = rolling_mean(s1000_s, w_main)
    s800_p250 = rolling_percentile(s800_ma20, L250, min_periods=120)
    s1000_p250 = rolling_percentile(s1000_ma20, L250, min_periods=120)

    series: List[Dict[str, Any]] = []
    for i, d in enumerate(dates):
        series.append(
            {
                "date": d,
                "close_2000": round_opt(close_2000[i], 2),
                "chg_2000_pct": round_opt(ret_2000[i], 2),
                "close_1000": round_opt(map_1000[d]["close"], 2),
                "close_800": round_opt(map_800[d]["close"], 2),
                "close_300": round_opt(map_300[d]["close"], 2),
                "turnover_all_yi": round_opt(t_all_s[i], 2),
                "turnover_all_ma20_yi": round_opt(ta_ma20[i], 2),
                "turnover_800_yi": round_opt(t_800_s[i], 2),
                "turnover_1000_yi": round_opt(t_1000_s[i], 2),
                "turnover_2000_yi": round_opt(t_2000_s[i], 2),
                "turnover_tail_yi": round_opt(t_tail_s[i], 2),
                "tail_share_pct": round_opt(tail_share_s[i], 2),
                "tail_share_ma20_pct": round_opt(tail_ma20[i], 2),
                "csi2000_share_pct": round_opt(csi2000_share_s[i], 2),
                "csi2000_share_ma20_pct": round_opt(c2000_ma20[i], 2),
                "small_micro_share_pct": round_opt(sm_share_s[i], 2),
                "small_micro_share_ma20_pct": round_opt(sm_ma20[i], 2),
                "small_to_large_ratio": round_opt(sm_to_large_s[i], 2),
                "rel_amihud_ma20": round_opt(rel_amihud_ma20[i], 2),
                "down_amihud_ma20": round_opt(down_ami_ma20[i], 3),
                "mkt_turnover_pct_250": round_opt(mkt_turn_p250[i], 1),
                "rel_hs300_bias60_pct": round_opt(rel_hs300_bias60[i], 2),
                "rel_1000_bias60_pct": round_opt(rel_1000_bias60[i], 2),
                "rzye_yi": round_opt(rzye_s[i], 1),
                "rzmre_yi": round_opt(rzmre_s[i], 1),
                "margin_ratio_pct": round_opt(margin_ratio_s[i], 2),
                "margin_ratio_ma20_pct": round_opt(margin_ma20[i], 2),
                "vol20_pct": round_opt(vol20[i], 3),
                "vol_ratio": round_opt(vol_ratio[i], 2),
                "dim_turnover_250": round_opt(dim_turn_250[i], 1),
                "dim_turnover_short_250": round_opt(dim_turn_short_250[i], 1),
                "dim_liquidity_250": round_opt(dim_liq_250[i], 1),
                "dim_spread_250": round_opt(dim_spread_250[i], 1),
                "dim_sentvol_250": round_opt(dim_sv_250[i], 1),
                "composite_250": round_opt(comp_250[i], 1),
                "dim_turnover_500": round_opt(dim_turn_500[i], 1),
                "dim_liquidity_500": round_opt(dim_liq_500[i], 1),
                "dim_spread_500": round_opt(dim_spread_500[i], 1),
                "dim_sentvol_500": round_opt(dim_sv_500[i], 1),
                "composite_500": round_opt(comp_500[i], 1),
            }
        )

    valid_series = [r for r in series if r["composite_250"] is not None]
    latest = valid_series[-1]
    prev_5 = valid_series[-6] if len(valid_series) >= 6 else None
    prev_20 = valid_series[-21] if len(valid_series) >= 21 else None

    recent_5d_chg = (
        round((latest["close_2000"] / prev_5["close_2000"] - 1.0) * 100.0, 2)
        if prev_5 and prev_5["close_2000"]
        else None
    )
    recent_20d_chg = (
        round((latest["close_2000"] / prev_20["close_2000"] - 1.0) * 100.0, 2)
        if prev_20 and prev_20["close_2000"]
        else None
    )
    comp_delta_5d = (
        round(latest["composite_250"] - prev_5["composite_250"], 1)
        if prev_5 and prev_5["composite_250"] is not None
        else None
    )

    # Size-tier latest table (4 tiers covering full A-share market)
    last_i = len(dates) - 1
    prev5_i = max(0, last_i - 5)
    n_all = int(round(map_all[dates[last_i]].get("cons_num") or 5200))
    n_tail = max(0, n_all - 3800)

    def tier_row(
        name: str,
        scope: str,
        cons: str,
        turn_yi: Optional[float],
        share_pct: Optional[float],
        ma20_pct: Optional[float],
        pct_250: Optional[float],
        pct_250_prev5: Optional[float],
    ) -> Dict[str, Any]:
        delta = (pct_250 - pct_250_prev5) if (pct_250 is not None and pct_250_prev5 is not None) else None
        reg = regime_info(pct_250, thresholds)
        return {
            "name": name,
            "scope": scope,
            "cons_label": cons,
            "turnover_yi": round_opt(turn_yi, 1),
            "share_pct": round_opt(share_pct, 2),
            "share_ma20_pct": round_opt(ma20_pct, 2),
            "pct_250": round_opt(pct_250, 1),
            "delta_5d": round_opt(delta, 1),
            "regime_key": reg["key"],
            "regime_label": reg["label"],
        }

    size_tiers = [
        tier_row(
            "尾部微盘池",
            "全A第3801名之外",
            f"约{n_tail}只",
            t_tail_s[last_i],
            tail_share_s[last_i],
            tail_ma20[last_i],
            tail_p250[last_i],
            tail_p250[prev5_i],
        ),
        tier_row(
            "中证2000 (932000)",
            "全A第1801–3800名",
            "2000只",
            t_2000_s[last_i],
            csi2000_share_s[last_i],
            c2000_ma20[last_i],
            c2000_p250[last_i],
            c2000_p250[prev5_i],
        ),
        tier_row(
            "中证1000 (000852)",
            "全A第801–1800名",
            "1000只",
            t_1000_s[last_i],
            s1000_s[last_i],
            s1000_ma20[last_i],
            s1000_p250[last_i],
            s1000_p250[prev5_i],
        ),
        tier_row(
            "中证800 (000906)",
            "全A前800大市值",
            "800只",
            t_800_s[last_i],
            s800_s[last_i],
            s800_ma20[last_i],
            s800_p250[last_i],
            s800_p250[prev5_i],
        ),
    ]

    diagnosis = build_diagnosis(latest, recent_5d_chg)
    now_cst = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")

    dashboard = {
        "meta": {
            "generated_at_cst": now_cst,
            "target": cfg["target"],
            "latest_index_date": latest["date"],
            "latest_margin_date": latest_margin_date,
            "history_start": valid_series[0]["date"],
            "history_end": valid_series[-1]["date"],
            "total_raw_days": len(series),
            "valid_days_250": len(valid_series),
            "valid_days_500": sum(1 for r in valid_series if r["composite_500"] is not None),
            "dimension_weights": dim_w,
            "thresholds": thresholds,
        },
        "latest": {
            **latest,
            "regime_250": regime_info(latest["composite_250"], thresholds),
            "regime_500": regime_info(latest["composite_500"], thresholds),
            "comp_delta_5d": comp_delta_5d,
            "index_5d_chg_pct": recent_5d_chg,
            "index_20d_chg_pct": recent_20d_chg,
            "recent_days": valid_series[-8:],
        },
        "diagnosis": diagnosis,
        "size_tiers": size_tiers,
        "series": valid_series,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    with (DATA_DIR / "daily_series.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(series[0].keys()))
        writer.writeheader()
        writer.writerows(series)

    with (DATA_DIR / "size_tier_breakdown.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(size_tiers[0].keys()))
        writer.writeheader()
        writer.writerows(size_tiers)

    save_json(DATA_DIR / "fetch_meta.json", dashboard["meta"])
    save_json(DOCS_DIR / "dashboard_data.json", dashboard)
    with (DOCS_DIR / "dashboard_data.js").open("w", encoding="utf-8") as f:
        f.write("window.__MICROCAP_CROWDING_DATA__ = ")
        json.dump(dashboard, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    return dashboard


def build_private_overlay(
    cfg: Dict[str, Any],
    dashboard: Dict[str, Any],
    rebuild_only: bool,
    proxy: str,
    no_system_proxy: bool,
) -> Optional[Dict[str, Any]]:
    """
    Strictly local-only: only runs when gitignored config/microcap.local.json exists.
    Never writes private fund code or NAV into any git-tracked directory.
    """
    local_cfg_rel = cfg.get("private_local_config")
    if not local_cfg_rel:
        return None
    local_cfg_path = ROOT / local_cfg_rel
    if not local_cfg_path.exists():
        return None

    local_cfg = load_json(local_cfg_path)
    fund_code = str(local_cfg.get("fund_code", "")).strip()
    display_label = str(local_cfg.get("display_label", "本地私密持仓")).strip()
    if not fund_code:
        return None

    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    nav_cache = PRIVATE_DIR / "private_fund_nav.json"

    if rebuild_only and nav_cache.exists():
        nav_rows = load_json(nav_cache)
    else:
        session = make_session(proxy=proxy, no_system_proxy=no_system_proxy)
        nav_rows = fetch_danjuan_fund_nav(session, fund_code, max_pages=8)
        save_json(nav_cache, nav_rows)

    nav_map = {r["date"]: r for r in nav_rows}
    series = dashboard["series"]
    aligned = [r for r in series if r["date"] in nav_map and r.get("close_2000")]
    if not aligned:
        return None

    base_nav = nav_map[aligned[0]["date"]]["nav"]
    base_2000 = aligned[0]["close_2000"]

    overlay_series: List[Dict[str, Any]] = []
    for i, r in enumerate(aligned):
        d = r["date"]
        nv = nav_map[d]
        cur_nav = nv["nav"]
        cur_2000 = r["close_2000"]
        alpha_idx = ((cur_nav / base_nav) / (cur_2000 / base_2000)) * 100.0 if (base_nav and base_2000 and cur_2000) else None

        alpha_20d = None
        if i >= 20:
            p20 = aligned[i - 20]
            p20_nav = nav_map[p20["date"]]["nav"]
            if p20_nav and p20["close_2000"]:
                ret_f = (cur_nav / p20_nav - 1.0) * 100.0
                ret_b = (cur_2000 / p20["close_2000"] - 1.0) * 100.0
                alpha_20d = ret_f - ret_b

        overlay_series.append(
            {
                "date": d,
                "nav": round_opt(cur_nav, 4),
                "pct": round_opt(nv.get("pct"), 2),
                "alpha_idx": round_opt(alpha_idx, 2),
                "alpha_20d_pct": round_opt(alpha_20d, 2),
            }
        )

    latest_ov = overlay_series[-1]
    latest_fund_raw = nav_rows[-1]

    def period_alpha(days: int) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        if len(aligned) <= days:
            return None, None, None
        cur_d = aligned[-1]["date"]
        prev_d = aligned[-1 - days]["date"]
        f_ret = (nav_map[cur_d]["nav"] / nav_map[prev_d]["nav"] - 1.0) * 100.0
        b_ret = (aligned[-1]["close_2000"] / aligned[-1 - days]["close_2000"] - 1.0) * 100.0
        return round(f_ret, 2), round(b_ret, 2), round(f_ret - b_ret, 2)

    f5, b5, a5 = period_alpha(5)
    f20, b20, a20 = period_alpha(20)
    f60, b60, a60 = period_alpha(60)

    if a20 is None:
        alpha_status = {"key": "mid", "label": "样本累计中"}
    elif a20 >= 1.0:
        alpha_status = {"key": "cool", "label": "超额走强"}
    elif a20 <= -1.0:
        alpha_status = {"key": "hot", "label": "超额衰减/内卷警戒"}
    else:
        alpha_status = {"key": "mid", "label": "超额平稳"}

    payload = {
        "display_label": display_label,
        "latest_date": latest_fund_raw["date"],
        "latest_nav": round_opt(latest_fund_raw["nav"], 4),
        "latest_pct": round_opt(latest_fund_raw.get("pct"), 2),
        "fund_5d_pct": f5,
        "bench_5d_pct": b5,
        "alpha_5d_pct": a5,
        "fund_20d_pct": f20,
        "bench_20d_pct": b20,
        "alpha_20d_pct": a20,
        "fund_60d_pct": f60,
        "bench_60d_pct": b60,
        "alpha_60d_pct": a60,
        "alpha_status": alpha_status,
        "recent_navs": nav_rows[-8:],
        "series": overlay_series,
    }

    save_json(DOCS_DIR / "private_overlay.json", payload)
    with (DOCS_DIR / "private_overlay.js").open("w", encoding="utf-8") as f:
        f.write("window.__MICROCAP_PRIVATE_OVERLAY__ = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Small/Micro-Cap 4D Crowding & Liquidity Monitor")
    parser.add_argument("--rebuild-only", action="store_true", help="Rebuild from cached raw JSON without network calls")
    parser.add_argument("--proxy", default=os.environ.get("PROXY_URL", ""), help="Optional HTTP/HTTPS proxy URL")
    parser.add_argument("--use-system-proxy", action="store_true", help="Use system/environment proxy settings (default)")
    parser.add_argument("--no-system-proxy", action="store_true", help="Ignore system/environment proxy settings")
    args = parser.parse_args()

    cfg = load_json(CONFIG_PATH)
    raw = (
        load_all_raw()
        if args.rebuild_only
        else fetch_all_raw(cfg, proxy=args.proxy, no_system_proxy=args.no_system_proxy)
    )
    dashboard = compute_and_export(cfg, raw)
    private_ov = build_private_overlay(
        cfg,
        dashboard,
        rebuild_only=args.rebuild_only,
        proxy=args.proxy,
        no_system_proxy=args.no_system_proxy,
    )

    lat = dashboard["latest"]
    diag = dashboard["diagnosis"]
    print("\n================ 小微盘拥挤度与流动性快报 ================")
    print(f"最新交易日: {lat['date']} | 中证2000: {lat['close_2000']} ({lat['chg_2000_pct']:+.2f}%) | 近5日: {lat['index_5d_chg_pct']:+.2f}% | 近20日: {lat['index_20d_chg_pct']:+.2f}%")
    print(f"综合拥挤度 (250日基线): {lat['composite_250']}% [{lat['regime_250']['label']}] (近5日变动 {lat['comp_delta_5d']:+.1f} pt)")
    if lat.get("composite_500") is not None:
        print(f"综合拥挤度 (500日基线): {lat['composite_500']}% [{lat['regime_500']['label']}]")
    print(f"  1. 交易与尾部拥挤 (35%): {lat['dim_turnover_250']}% (尾部微盘占全A {lat['tail_share_pct']}% | 中证2000占全A {lat['csi2000_share_pct']}%)")
    print(f"  2. 流动性脆弱度   (25%): {lat['dim_liquidity_250']}% (相对Amihud {lat['rel_amihud_ma20']}x | 全A成交水位分位 {lat['mkt_turnover_pct_250']}%)")
    print(f"  3. 大小盘剪刀差   (25%): {lat['dim_spread_250']}% (相对沪深300 60日乖离 {lat['rel_hs300_bias60_pct']:+.2f}%)")
    print(f"  4. 杠杆与波动加速 (15%): {lat['dim_sentvol_250']}% (融资买入占比 {lat['margin_ratio_pct']}% | 波动率比值 {lat['vol_ratio']}x)")
    print(f"自动诊断: {diag['headline']}")
    if private_ov:
        print(f"[本地私密叠加] {private_ov['display_label']} | {private_ov['latest_date']} 净值 {private_ov['latest_nav']} ({private_ov['latest_pct']:+.2f}%) | 近20日超额Alpha: {private_ov['alpha_20d_pct']:+.2f}% [{private_ov['alpha_status']['label']}]")
    print("==========================================================")


if __name__ == "__main__":
    main()
