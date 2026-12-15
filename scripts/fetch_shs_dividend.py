#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
931157 / 007751 中证沪港深红利成长低波动指数 专属四维拥挤度监控引擎

核心维度（每维 0-100 经验分位数）：
1. 交易拥挤度 (35%): 931157 成交额 / (中证全指成交额 + 港股通总成交额) 的滚动均值分位
2. 资金与行业热度 (25%):
   - 007751 真实持仓行业权重加权的新浪主力净流入分位 (45%)
   - A+H 红利低波双 ETF (512890 + 513630) 相对全市场成交热度分位 (30%)
   - 港股通南向资金 20 日净买入分位 (25%)
3. 估值与股息拥挤度 (25%):
   - 100 - [盈利收益率利差 (100 / 931157_PE - 10Y国债收益率) 的历史分位]
   - 同步展示蛋卷官方 CSI931157 股息率、股息利差、PE/PB 历史分位与 ROE
4. 波动与斜率拥挤度 (15%):
   - 60 日均线乖离率分位 (55%) + "低波变高波"指标 (20日波动率/120日波动率) 分位 (45%)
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
CONFIG_PATH = ROOT / "config" / "shs_dividend.json"
DATA_DIR = ROOT / "data" / "shs_dividend"
RAW_DIR = DATA_DIR / "raw"
DOCS_DIR = ROOT / "docs" / "shs-dividend"
SIBLING_SECTOR_HISTORY = ROOT / "data" / "history"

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
            "open": safe_float(item.get("open")),
            "high": safe_float(item.get("high")),
            "low": safe_float(item.get("low")),
            "close": close,
            "change_pct": safe_float(item.get("changePct")),
            "volume": safe_float(item.get("tradingVol")),
            "turnover_yi": safe_float(item.get("tradingValue")),
            "pe": safe_float(item.get("peg")),
        }
    return [out[k] for k in sorted(out.keys())]


def fetch_china_10y_yield(session: requests.Session, max_pages: int = 3) -> List[Dict[str, Any]]:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    records: Dict[str, Dict[str, Any]] = {}
    for page in range(1, max_pages + 1):
        payload = http_get_json(
            session,
            url,
            params={
                "sortColumns": "SOLAR_DATE",
                "sortTypes": "-1",
                "pageSize": "500",
                "pageNumber": str(page),
                "reportName": "RPTA_WEB_TREASURYYIELD",
                "columns": "SOLAR_DATE,EMM00166466,EMM00588704",
            },
        )
        data = (payload.get("result") or {}).get("data") or []
        if not data:
            break
        for row in data:
            d = fmt_date_ymd(row.get("SOLAR_DATE", ""))
            y10 = safe_float(row.get("EMM00166466"))
            y2 = safe_float(row.get("EMM00588704"))
            if d and y10 is not None:
                records[d] = {"date": d, "yield_10y": y10, "yield_2y": y2}
        if len(data) < 500:
            break
    return [records[k] for k in sorted(records.keys())]


def fetch_southbound_flow(session: requests.Session, max_pages: int = 4) -> List[Dict[str, Any]]:
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    by_date: Dict[str, Dict[str, float]] = {}
    for page in range(1, max_pages + 1):
        payload = http_get_json(
            session,
            url,
            params={
                "sortColumns": "TRADE_DATE",
                "sortTypes": "-1",
                "pageSize": "500",
                "pageNumber": str(page),
                "reportName": "RPT_MUTUAL_DEAL_HISTORY",
                "columns": "MUTUAL_TYPE,TRADE_DATE,NET_DEAL_AMT,DEAL_AMT",
                "filter": '(MUTUAL_TYPE in ("002","004"))',
            },
        )
        data = (payload.get("result") or {}).get("data") or []
        if not data:
            break
        for row in data:
            d = fmt_date_ymd(row.get("TRADE_DATE", ""))
            mtype = str(row.get("MUTUAL_TYPE", ""))
            net_m = safe_float(row.get("NET_DEAL_AMT"))
            deal_m = safe_float(row.get("DEAL_AMT"))
            if not d:
                continue
            slot = by_date.setdefault(d, {})
            if net_m is not None:
                slot[f"net_{mtype}"] = net_m
            if deal_m is not None:
                slot[f"deal_{mtype}"] = deal_m
        if len(data) < 500:
            break

    out: List[Dict[str, Any]] = []
    for d in sorted(by_date.keys()):
        slot = by_date[d]
        net_vals = [slot[k] for k in ("net_002", "net_004") if k in slot]
        deal_vals = [slot[k] for k in ("deal_002", "deal_004") if k in slot]
        if not net_vals and not deal_vals:
            continue
        # Unit in Eastmoney RPT_MUTUAL_DEAL_HISTORY is 百万元 -> divide by 100 for 亿元
        out.append(
            {
                "date": d,
                "net_buy_yi": round(sum(net_vals) / 100.0, 4) if net_vals else None,
                "deal_amt_yi": round(sum(deal_vals) / 100.0, 4) if deal_vals else None,
            }
        )
    return out


def fetch_danjuan_fund_nav(session: requests.Session, fund_code: str, max_pages: int = 8) -> List[Dict[str, Any]]:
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
    # Fill missing daily pct if latest item omits it
    dates = sorted(records.keys())
    for idx in range(1, len(dates)):
        cur = records[dates[idx]]
        prev = records[dates[idx - 1]]
        if cur["pct"] is None and prev["nav"]:
            cur["pct"] = round((cur["nav"] / prev["nav"] - 1.0) * 100.0, 2)
    return [records[d] for d in dates]


def fetch_danjuan_index_eva(session: requests.Session, dj_code: str) -> Dict[str, Any]:
    detail_url = f"https://danjuanfunds.com/djapi/index_eva/detail/{dj_code}"
    detail_payload = http_get_json(
        session, detail_url, headers={"Referer": "https://danjuanfunds.com/"}
    )
    d = detail_payload.get("data") or {}
    return {
        "index_code": d.get("index_code", dj_code),
        "name": d.get("name", "红利成长LV"),
        "pe": safe_float(d.get("pe")),
        "pb": safe_float(d.get("pb")),
        "pe_percentile": round(safe_float(d.get("pe_percentile")) * 100.0, 2)
        if safe_float(d.get("pe_percentile")) is not None
        else None,
        "pb_percentile": round(safe_float(d.get("pb_percentile")) * 100.0, 2)
        if safe_float(d.get("pb_percentile")) is not None
        else None,
        "roe_pct": round(safe_float(d.get("roe")) * 100.0, 2)
        if safe_float(d.get("roe")) is not None
        else None,
        "dividend_yield_pct": round(safe_float(d.get("yeild")) * 100.0, 2)
        if safe_float(d.get("yeild")) is not None
        else None,
        "eva_type": d.get("eva_type"),
        "date": d.get("date"),
    }


def fetch_sina_etf_kline(
    session: requests.Session, sina_symbol: str, datalen: int = 850
) -> List[Dict[str, Any]]:
    url = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
    payload = http_get_json(
        session,
        url,
        params={"symbol": sina_symbol, "scale": "240", "ma": "no", "datalen": str(datalen)},
        headers={"Referer": "https://finance.sina.com.cn/"},
    )
    out: Dict[str, Dict[str, Any]] = {}
    for row in payload or []:
        d = fmt_date_ymd(row.get("day", ""))
        close = safe_float(row.get("close"))
        vol = safe_float(row.get("volume"))
        if not d or close is None or vol is None:
            continue
        # Approximation of daily turnover (亿元) from close * shares / 1e8
        turnover_yi = (close * vol) / 1e8
        out[d] = {
            "date": d,
            "close": close,
            "volume": vol,
            "turnover_yi": round(turnover_yi, 4),
        }
    return [out[k] for k in sorted(out.keys())]


def load_sibling_sina_sector(sector_id: str) -> Dict[str, Dict[str, Any]]:
    """Optional seed from sibling etf-sector-crowding history CSV to reduce requests."""
    p = SIBLING_SECTOR_HISTORY / f"{sector_id}.csv"
    records: Dict[str, Dict[str, Any]] = {}
    if not p.exists():
        return records
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = fmt_date_ymd(row.get("date", ""))
            r0_raw = safe_float(row.get("main_net_inflow"))
            if not d or r0_raw is None:
                continue
            records[d] = {
                "date": d,
                "r0_net_yi": round(r0_raw / 1e8, 4),
                "r0_ratio_pct": safe_float(row.get("main_net_ratio")),
                "avg_changeratio_pct": safe_float(row.get("pct_change")),
            }
    return records


def fetch_sina_sector_flow(
    session: requests.Session,
    sector_id: str,
    sina_id: str,
    existing: Dict[str, Dict[str, Any]],
    target_days: int = 600,
) -> List[Dict[str, Any]]:
    merged = dict(existing)
    # Also seed from sibling repo if local cache is sparse
    if len(merged) < 350:
        for d, v in load_sibling_sina_sector(sector_id).items():
            merged.setdefault(d, v)

    pages_needed = 1 if len(merged) >= 520 else max(1, math.ceil(target_days / 60))
    url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_zjlrqs"
    for page in range(1, pages_needed + 1):
        payload = http_get_json(
            session,
            url,
            params={
                "page": str(page),
                "num": "60",
                "sort": "opendate",
                "asc": "0",
                "bankuai": sina_id,
            },
            headers={"Referer": "https://vip.stock.finance.sina.com.cn/moneyflow/"},
        )
        if not payload:
            break
        for row in payload:
            d = fmt_date_ymd(row.get("opendate", ""))
            r0_raw = safe_float(row.get("r0_net"))
            r0_ratio = safe_float(row.get("r0_ratio"))
            chg = safe_float(row.get("avg_changeratio"))
            if not d or r0_raw is None:
                continue
            # Sina r0_net is in 元 -> divide by 1e8 for 亿元
            merged[d] = {
                "date": d,
                "r0_net_yi": round(r0_raw / 1e8, 4),
                "r0_ratio_pct": round(r0_ratio * 100.0, 4) if r0_ratio is not None else None,
                "avg_changeratio_pct": round(chg * 100.0, 4) if chg is not None else None,
            }
        time.sleep(0.18)
    return [merged[d] for d in sorted(merged.keys())]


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


def build_diagnosis(latest: Dict[str, Any], recent_5d_chg: Optional[float], recent_10d_chg: Optional[float]) -> Dict[str, Any]:
    comp = latest.get("composite_250")
    t_pct = latest.get("dim_turnover_250")
    f_pct = latest.get("dim_flow_250")
    v_pct = latest.get("dim_valuation_250")
    m_pct = latest.get("dim_momvol_250")
    vol_ratio = latest.get("vol_ratio")
    erp = latest.get("erp_pct")

    rising = (recent_5d_chg is not None and recent_5d_chg > 0) or (
        recent_10d_chg is not None and recent_10d_chg > 0
    )

    if comp is None:
        return {
            "state_key": "na",
            "headline": "样本不足，暂无法诊断",
            "summary": "历史数据尚未达到分位基线要求。",
            "bullets": [],
        }

    # Determine specific slow-rise vs overheating verdict
    if comp >= 80 or (t_pct is not None and t_pct >= 80 and m_pct is not None and m_pct >= 75):
        state_key = "hot"
        headline = "交易与情绪进入过热区（大波段警戒）"
        summary = "成交占比、资金热度或波动斜率已明显偏热，红利低波正出现避险共识一致化特征，不宜追高，可结合个人仓位考虑逢高兑现超配部分。"
    elif rising and (t_pct is not None and t_pct < 55) and (v_pct is not None and v_pct >= 75):
        state_key = "warm"
        headline = "估值温和偏贵（温水煮青蛙警戒）"
        summary = "近期价格稳步抬升、盘面成交并未显著拥挤，但盈利收益率利差已压缩至历史偏低分位，赔率变薄，更适合停止追高/放慢加仓节奏。"
    elif rising and (t_pct is not None and t_pct < 55) and (vol_ratio is not None and vol_ratio < 1.25):
        state_key = "cool"
        headline = "健康慢涨（低拥挤顺风期）"
        summary = "指数近期缓慢抬升，但相对全市场的成交额占比不高、短期波动率未放大（仍保持低波属性），属于典型的长线温和配置/填权行情，尚无拥挤踩踏风险。"
    elif comp <= 30:
        state_key = "cold"
        headline = "冷清低拥挤（高性价比配置区）"
        summary = "四个维度综合处于历史偏冷/低位区间，交易关注度低且安全边际较厚，适合按既定计划分批布局或正常定投。"
    elif comp >= 65:
        state_key = "warm"
        headline = "综合偏热（控制追高节奏）"
        summary = "部分维度已升温至偏热区间，虽未触发极端过热警戒，但短期胜率与赔率较冷清期有所回落。"
    else:
        state_key = "mid"
        headline = "中性平稳运行（无明显过热信号）"
        summary = "综合拥挤度处于历史中枢附近，量能、资金、估值锚与波动结构相对均衡。"

    bullets = []
    if t_pct is not None:
        bullets.append(
            f"交易拥挤度 {t_pct:.1f}%（931157 占跨市场总成交 {latest.get('turnover_share_pct', 0):.2f}%，20日均值 {latest.get('turnover_share_ma20_pct', 0):.2f}%）"
        )
    if f_pct is not None:
        bullets.append(
            f"资金与行业加权热度 {f_pct:.1f}%（007751 行业加权主力分位 {latest.get('weighted_sector_pct_250', 0):.1f}%、双红利ETF成交热度 {latest.get('etf_heat_pct_250', 0):.1f}%、南向资金分位 {latest.get('southbound_pct_250', 0):.1f}%）"
        )
    if v_pct is not None and erp is not None:
        bullets.append(
            f"估值/利差拥挤度 {v_pct:.1f}%（CSI PE={latest.get('pe', 0):.2f}，盈利收益率利差 ERP={erp:+.2f}%，10Y国债={latest.get('yield_10y', 0):.2f}%）"
        )
    if m_pct is not None and vol_ratio is not None:
        bullets.append(
            f"波动与斜率拥挤度 {m_pct:.1f}%（60日均线乖离率 {latest.get('bias60_pct', 0):+.2f}%，20/120日波动率比值 {vol_ratio:.2f}）"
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
    start_date = (today - dt.timedelta(days=int(cfg["model"]["history_calendar_days"]))).isoformat()
    end_date = today.isoformat()
    t = cfg["target"]

    print(f"[1/7] Fetching CSI {t['index_code']} ({t['index_short']}) from {start_date} to {end_date} ...")
    idx_931157 = fetch_csi_index_perf(session, t["index_code"], start_date, end_date)
    save_json(RAW_DIR / "csi_931157.json", idx_931157)

    print(f"[2/7] Fetching CSI {t['market_index_code']} (全A), {t['benchmark_index_code']} (沪深300), {t['peer_index_code']} (红利低波) ...")
    idx_000985 = fetch_csi_index_perf(session, t["market_index_code"], start_date, end_date)
    idx_000300 = fetch_csi_index_perf(session, t["benchmark_index_code"], start_date, end_date)
    idx_peer = fetch_csi_index_perf(session, t["peer_index_code"], start_date, end_date)
    save_json(RAW_DIR / "csi_000985.json", idx_000985)
    save_json(RAW_DIR / "csi_000300.json", idx_000300)
    save_json(RAW_DIR / "csi_peer.json", idx_peer)

    print("[3/7] Fetching China 10Y Treasury Yield ...")
    treasury = fetch_china_10y_yield(session, max_pages=3)
    save_json(RAW_DIR / "china_10y_yield.json", treasury)

    print("[4/7] Fetching Southbound (港股通南向资金) ...")
    southbound = fetch_southbound_flow(session, max_pages=4)
    save_json(RAW_DIR / "southbound.json", southbound)

    print(f"[5/7] Fetching Danjuan {t['fund_code']} NAV & {t['danjuan_index_code']} official valuation ...")
    fund_nav = fetch_danjuan_fund_nav(session, t["fund_code"], max_pages=8)
    dj_eva = fetch_danjuan_index_eva(session, t["danjuan_index_code"])
    save_json(RAW_DIR / "fund_007751_nav.json", fund_nav)
    save_json(RAW_DIR / "danjuan_eva.json", dj_eva)

    print("[6/7] Fetching A+H Dividend Low-Vol proxy ETFs (512890, 513630) ...")
    etf_data: Dict[str, List[Dict[str, Any]]] = {}
    for etf in cfg["proxy_etfs"]:
        etf_data[etf["code"]] = fetch_sina_etf_kline(session, etf["sina_symbol"], datalen=850)
        time.sleep(0.15)
    save_json(RAW_DIR / "proxy_etfs.json", etf_data)

    print("[7/7] Fetching 9 weighted Sina sector money flows ...")
    sector_flows: Dict[str, List[Dict[str, Any]]] = {}
    cache_path = RAW_DIR / "sina_sectors.json"
    existing_all = load_json(cache_path) if cache_path.exists() else {}
    for sec in cfg["weighted_sectors"]:
        sid = sec["id"]
        existing_map = {row["date"]: row for row in existing_all.get(sid, [])}
        sector_flows[sid] = fetch_sina_sector_flow(
            session, sid, sec["sina_id"], existing_map, target_days=600
        )
    save_json(cache_path, sector_flows)

    return {
        "idx_931157": idx_931157,
        "idx_000985": idx_000985,
        "idx_000300": idx_000300,
        "idx_peer": idx_peer,
        "treasury": treasury,
        "southbound": southbound,
        "fund_nav": fund_nav,
        "dj_eva": dj_eva,
        "etf_data": etf_data,
        "sector_flows": sector_flows,
    }


def load_all_raw() -> Dict[str, Any]:
    return {
        "idx_931157": load_json(RAW_DIR / "csi_931157.json"),
        "idx_000985": load_json(RAW_DIR / "csi_000985.json"),
        "idx_000300": load_json(RAW_DIR / "csi_000300.json"),
        "idx_peer": load_json(RAW_DIR / "csi_peer.json"),
        "treasury": load_json(RAW_DIR / "china_10y_yield.json"),
        "southbound": load_json(RAW_DIR / "southbound.json"),
        "fund_nav": load_json(RAW_DIR / "fund_007751_nav.json"),
        "dj_eva": load_json(RAW_DIR / "danjuan_eva.json"),
        "etf_data": load_json(RAW_DIR / "proxy_etfs.json"),
        "sector_flows": load_json(RAW_DIR / "sina_sectors.json"),
    }


def compute_and_export(cfg: Dict[str, Any], raw: Dict[str, Any]) -> Dict[str, Any]:
    model = cfg["model"]
    w_main = int(model["rolling_window_main"])
    w_short = int(model["rolling_window_short"])
    L250 = int(model["baseline_250"])
    L500 = int(model["baseline_500"])
    dim_w = model["dimension_weights"]
    flow_w = model["flow_subweights"]
    mv_w = model["momentum_vol_subweights"]
    thresholds = model["thresholds"]

    # Master trading calendar = dates where CSI 931157 AND CSI 000985 both exist
    map_931157 = {r["date"]: r for r in raw["idx_931157"]}
    map_000985 = {r["date"]: r for r in raw["idx_000985"]}
    map_000300 = {r["date"]: r for r in raw["idx_000300"]}
    map_peer = {r["date"]: r for r in raw["idx_peer"]}
    map_yield = {r["date"]: r for r in raw["treasury"]}
    map_sb = {r["date"]: r for r in raw["southbound"]}
    map_nav = {r["date"]: r for r in raw["fund_nav"]}
    etf_maps = {code: {r["date"]: r for r in rows} for code, rows in raw["etf_data"].items()}

    dates = sorted(set(map_931157.keys()) & set(map_000985.keys()))
    if len(dates) < 150:
        raise RuntimeError(f"Insufficient aligned trading days: {len(dates)}")

    # Precompute each weighted Sina sector's 20d r0_net percentile on its own series
    sector_pct_250: Dict[str, Dict[str, Optional[float]]] = {}
    sector_pct_500: Dict[str, Dict[str, Optional[float]]] = {}
    sector_latest_rows: List[Dict[str, Any]] = []
    total_mapped_w = sum(s["fund_weight_pct"] for s in cfg["weighted_sectors"])

    for sec in cfg["weighted_sectors"]:
        sid = sec["id"]
        srows = sorted(raw["sector_flows"].get(sid, []), key=lambda x: x["date"])
        sdates = [r["date"] for r in srows]
        r0_vals = [safe_float(r.get("r0_net_yi")) for r in srows]
        r0_ma20 = rolling_mean(r0_vals, w_main)
        r0_p250 = rolling_percentile(r0_ma20, L250, min_periods=120)
        r0_p500 = rolling_percentile(r0_ma20, L500, min_periods=180)
        sector_pct_250[sid] = {sdates[i]: r0_p250[i] for i in range(len(sdates))}
        sector_pct_500[sid] = {sdates[i]: r0_p500[i] for i in range(len(sdates))}

        if srows:
            last_idx = len(srows) - 1
            p_now = r0_p250[last_idx]
            p_5d = r0_p250[last_idx - 5] if last_idx >= 5 else None
            delta_5d = (p_now - p_5d) if (p_now is not None and p_5d is not None) else None
            reg = regime_info(p_now, thresholds)
            sector_latest_rows.append(
                {
                    "id": sid,
                    "name": sec["name"],
                    "etf": sec["etf"],
                    "fund_weight_pct": sec["fund_weight_pct"],
                    "norm_weight_pct": round(sec["fund_weight_pct"] / total_mapped_w * 100.0, 2),
                    "latest_date": srows[last_idx]["date"],
                    "r0_net_yi": round_opt(r0_vals[last_idx], 2),
                    "r0_ma20_yi": round_opt(r0_ma20[last_idx], 2),
                    "pct_250": round_opt(p_now, 1),
                    "delta_5d": round_opt(delta_5d, 1),
                    "regime_key": reg["key"],
                    "regime_label": reg["label"],
                    "chg_pct": round_opt(safe_float(srows[last_idx].get("avg_changeratio_pct")), 2),
                }
            )

    # Align raw daily arrays along master dates (with gentle forward-fill for 10Y yield & sectors on HK/CN edge dates)
    closes: List[Optional[float]] = []
    rets: List[Optional[float]] = []
    turn_931157: List[Optional[float]] = []
    turn_mkt: List[Optional[float]] = []
    turn_share: List[Optional[float]] = []
    peer_share: List[Optional[float]] = []
    pe_series: List[Optional[float]] = []
    y10_series: List[Optional[float]] = []
    erp_series: List[Optional[float]] = []
    sb_net_series: List[Optional[float]] = []
    etf_share_series: List[Optional[float]] = []
    wsec_p250_series: List[Optional[float]] = []
    wsec_p500_series: List[Optional[float]] = []
    nav_series: List[Optional[float]] = []
    hs300_series: List[Optional[float]] = []
    peer_close_series: List[Optional[float]] = []

    last_y10: Optional[float] = None
    last_sec_250: Dict[str, Optional[float]] = {}
    last_sec_500: Dict[str, Optional[float]] = {}

    for i, d in enumerate(dates):
        r9 = map_931157[d]
        rm = map_000985[d]
        r3 = map_000300.get(d)
        rp = map_peer.get(d)
        sb = map_sb.get(d)
        nv = map_nav.get(d)

        c = r9["close"]
        closes.append(c)
        if i == 0 or closes[i - 1] is None or closes[i - 1] == 0:
            rets.append(r9.get("change_pct"))
        else:
            rets.append((c / closes[i - 1] - 1.0) * 100.0)

        t9 = r9.get("turnover_yi")
        tm = rm.get("turnover_yi")
        sb_deal = sb.get("deal_amt_yi") if sb else None
        denom = (tm + (sb_deal or 0.0)) if tm is not None else None
        turn_931157.append(t9)
        turn_mkt.append(denom)
        turn_share.append((t9 / denom * 100.0) if (t9 is not None and denom and denom > 0) else None)

        tp = rp.get("turnover_yi") if rp else None
        peer_share.append((tp / tm * 100.0) if (tp is not None and tm and tm > 0) else None)

        pe_v = r9.get("pe")
        pe_series.append(pe_v)

        if d in map_yield and map_yield[d]["yield_10y"] is not None:
            last_y10 = map_yield[d]["yield_10y"]
        y10_series.append(last_y10)

        if pe_v is not None and pe_v > 0 and last_y10 is not None:
            erp_series.append(100.0 / pe_v - last_y10)
        else:
            erp_series.append(None)

        sb_net_series.append(sb.get("net_buy_yi") if sb else None)

        # Weighted A+H dividend low-vol ETF turnover share (% of market turnover)
        etf_pairs: List[Tuple[Optional[float], float]] = []
        for etf in cfg["proxy_etfs"]:
            erow = etf_maps.get(etf["code"], {}).get(d)
            if erow and erow.get("turnover_yi") is not None and denom and denom > 0:
                etf_pairs.append((erow["turnover_yi"] / denom * 100.0, float(etf["weight"])))
        etf_share_series.append(weighted_average(etf_pairs))

        # Weighted 007751 sector money-flow crowding
        sec_pairs_250: List[Tuple[Optional[float], float]] = []
        sec_pairs_500: List[Tuple[Optional[float], float]] = []
        for sec in cfg["weighted_sectors"]:
            sid = sec["id"]
            if d in sector_pct_250[sid] and sector_pct_250[sid][d] is not None:
                last_sec_250[sid] = sector_pct_250[sid][d]
            if d in sector_pct_500[sid] and sector_pct_500[sid][d] is not None:
                last_sec_500[sid] = sector_pct_500[sid][d]
            sec_pairs_250.append((last_sec_250.get(sid), float(sec["fund_weight_pct"])))
            sec_pairs_500.append((last_sec_500.get(sid), float(sec["fund_weight_pct"])))
        wsec_p250_series.append(weighted_average(sec_pairs_250))
        wsec_p500_series.append(weighted_average(sec_pairs_500))

        nav_series.append(nv["nav"] if nv else None)
        hs300_series.append(r3["close"] if r3 else None)
        peer_close_series.append(rp["close"] if rp else None)

    # Dimension 1: Turnover share rolling means & percentiles
    ts_ma20 = rolling_mean(turn_share, w_main)
    ts_ma5 = rolling_mean(turn_share, w_short)
    dim_turn_250 = rolling_percentile(ts_ma20, L250, min_periods=120)
    dim_turn_500 = rolling_percentile(ts_ma20, L500, min_periods=180)
    dim_turn_short_250 = rolling_percentile(ts_ma5, L250, min_periods=120)

    # Dimension 2: Flow & weighted sector heat
    etf_ma20 = rolling_mean(etf_share_series, w_main)
    etf_p250 = rolling_percentile(etf_ma20, L250, min_periods=120)
    etf_p500 = rolling_percentile(etf_ma20, L500, min_periods=180)

    sb_ma20 = rolling_mean(sb_net_series, w_main)
    sb_p250 = rolling_percentile(sb_ma20, L250, min_periods=120)
    sb_p500 = rolling_percentile(sb_ma20, L500, min_periods=180)

    dim_flow_250: List[Optional[float]] = []
    dim_flow_500: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_flow_250.append(
            weighted_average(
                [
                    (wsec_p250_series[i], flow_w["weighted_sector"]),
                    (etf_p250[i], flow_w["etf_heat"]),
                    (sb_p250[i], flow_w["southbound"]),
                ]
            )
        )
        dim_flow_500.append(
            weighted_average(
                [
                    (wsec_p500_series[i], flow_w["weighted_sector"]),
                    (etf_p500[i], flow_w["etf_heat"]),
                    (sb_p500[i], flow_w["southbound"]),
                ]
            )
        )

    # Dimension 3: Valuation / ERP crowding = 100 - percentile(ERP)
    erp_p250 = rolling_percentile(erp_series, L250, min_periods=120)
    erp_p500 = rolling_percentile(erp_series, L500, min_periods=180)
    dim_val_250 = [(100.0 - v) if v is not None else None for v in erp_p250]
    dim_val_500 = [(100.0 - v) if v is not None else None for v in erp_p500]

    # Dimension 4: Momentum (MA60 bias) & Low-Vol Breakdown (vol20 / vol120)
    ma60 = rolling_mean(closes, 60)
    bias60 = [
        ((closes[i] / ma60[i] - 1.0) * 100.0) if (closes[i] is not None and ma60[i]) else None
        for i in range(len(dates))
    ]
    vol20 = rolling_std(rets, 20)
    vol120 = rolling_std(rets, 120)
    vol_ratio = [
        (vol20[i] / vol120[i]) if (vol20[i] is not None and vol120[i] and vol120[i] > 0) else None
        for i in range(len(dates))
    ]

    bias_p250 = rolling_percentile(bias60, L250, min_periods=120)
    bias_p500 = rolling_percentile(bias60, L500, min_periods=180)
    vr_p250 = rolling_percentile(vol_ratio, L250, min_periods=120)
    vr_p500 = rolling_percentile(vol_ratio, L500, min_periods=180)

    dim_mv_250: List[Optional[float]] = []
    dim_mv_500: List[Optional[float]] = []
    for i in range(len(dates)):
        dim_mv_250.append(
            weighted_average([(bias_p250[i], mv_w["bias60"]), (vr_p250[i], mv_w["vol_ratio"])])
        )
        dim_mv_500.append(
            weighted_average([(bias_p500[i], mv_w["bias60"]), (vr_p500[i], mv_w["vol_ratio"])])
        )

    # Composite Crowding Score (0-100)
    comp_250: List[Optional[float]] = []
    comp_500: List[Optional[float]] = []
    for i in range(len(dates)):
        comp_250.append(
            weighted_average(
                [
                    (dim_turn_250[i], dim_w["turnover"]),
                    (dim_flow_250[i], dim_w["flow"]),
                    (dim_val_250[i], dim_w["valuation"]),
                    (dim_mv_250[i], dim_w["momentum_vol"]),
                ]
            )
        )
        comp_500.append(
            weighted_average(
                [
                    (dim_turn_500[i], dim_w["turnover"]),
                    (dim_flow_500[i], dim_w["flow"]),
                    (dim_val_500[i], dim_w["valuation"]),
                    (dim_mv_500[i], dim_w["momentum_vol"]),
                ]
            )
        )

    # Assemble daily records
    series: List[Dict[str, Any]] = []
    for i, d in enumerate(dates):
        series.append(
            {
                "date": d,
                "close": round_opt(closes[i], 2),
                "chg_pct": round_opt(rets[i], 2),
                "nav_007751": round_opt(nav_series[i], 4),
                "hs300": round_opt(hs300_series[i], 2),
                "peer_close": round_opt(peer_close_series[i], 2),
                "turnover_931157_yi": round_opt(turn_931157[i], 2),
                "turnover_mkt_yi": round_opt(turn_mkt[i], 2),
                "turnover_share_pct": round_opt(turn_share[i], 3),
                "turnover_share_ma20_pct": round_opt(ts_ma20[i], 3),
                "turnover_share_ma5_pct": round_opt(ts_ma5[i], 3),
                "peer_share_pct": round_opt(peer_share[i], 3),
                "pe": round_opt(pe_series[i], 2),
                "yield_10y": round_opt(y10_series[i], 3),
                "erp_pct": round_opt(erp_series[i], 2),
                "southbound_net_yi": round_opt(sb_net_series[i], 2),
                "southbound_ma20_yi": round_opt(sb_ma20[i], 2),
                "southbound_pct_250": round_opt(sb_p250[i], 1),
                "etf_heat_pct_250": round_opt(etf_p250[i], 1),
                "weighted_sector_pct_250": round_opt(wsec_p250_series[i], 1),
                "bias60_pct": round_opt(bias60[i], 2),
                "vol20_pct": round_opt(vol20[i], 3),
                "vol_ratio": round_opt(vol_ratio[i], 2),
                "dim_turnover_250": round_opt(dim_turn_250[i], 1),
                "dim_turnover_short_250": round_opt(dim_turn_short_250[i], 1),
                "dim_flow_250": round_opt(dim_flow_250[i], 1),
                "dim_valuation_250": round_opt(dim_val_250[i], 1),
                "dim_momvol_250": round_opt(dim_mv_250[i], 1),
                "composite_250": round_opt(comp_250[i], 1),
                "dim_turnover_500": round_opt(dim_turn_500[i], 1),
                "dim_flow_500": round_opt(dim_flow_500[i], 1),
                "dim_valuation_500": round_opt(dim_val_500[i], 1),
                "dim_momvol_500": round_opt(dim_mv_500[i], 1),
                "composite_500": round_opt(comp_500[i], 1),
            }
        )

    # Filter chart series to valid composite_250 dates (still keeps ~2 years full history!)
    valid_series = [r for r in series if r["composite_250"] is not None]
    latest = valid_series[-1]
    prev_5 = valid_series[-6] if len(valid_series) >= 6 else None
    prev_10 = valid_series[-11] if len(valid_series) >= 11 else None
    prev_20 = valid_series[-21] if len(valid_series) >= 21 else None

    recent_5d_chg = (
        round((latest["close"] / prev_5["close"] - 1.0) * 100.0, 2)
        if prev_5 and prev_5["close"]
        else None
    )
    recent_10d_chg = (
        round((latest["close"] / prev_10["close"] - 1.0) * 100.0, 2)
        if prev_10 and prev_10["close"]
        else None
    )
    recent_20d_chg = (
        round((latest["close"] / prev_20["close"] - 1.0) * 100.0, 2)
        if prev_20 and prev_20["close"]
        else None
    )
    comp_delta_5d = (
        round(latest["composite_250"] - prev_5["composite_250"], 1)
        if prev_5 and prev_5["composite_250"] is not None
        else None
    )

    # Live fund 007751 latest NAV (may be 1 day newer than CSI cross-border settlement!)
    fund_rows = sorted(raw["fund_nav"], key=lambda x: x["date"])
    fund_latest = fund_rows[-1] if fund_rows else {}
    fund_5d = None
    if len(fund_rows) >= 6 and fund_rows[-6]["nav"]:
        fund_5d = round((fund_rows[-1]["nav"] / fund_rows[-6]["nav"] - 1.0) * 100.0, 2)

    dj_eva = dict(raw["dj_eva"])
    latest_y10 = latest.get("yield_10y")
    if dj_eva.get("dividend_yield_pct") is not None and latest_y10 is not None:
        dj_eva["dividend_spread_pct"] = round(dj_eva["dividend_yield_pct"] - latest_y10, 2)
    else:
        dj_eva["dividend_spread_pct"] = None

    # Sort weighted sectors by fund weight descending
    sector_latest_rows.sort(key=lambda x: x["fund_weight_pct"], reverse=True)

    # Proxy ETF latest snapshot
    proxy_etf_latest = []
    for etf in cfg["proxy_etfs"]:
        erows = sorted(raw["etf_data"].get(etf["code"], []), key=lambda x: x["date"])
        if not erows:
            continue
        last_e = erows[-1]
        e_prev = erows[-2] if len(erows) >= 2 else None
        e_chg = round((last_e["close"] / e_prev["close"] - 1.0) * 100.0, 2) if e_prev and e_prev["close"] else None
        e_ma20 = round(sum(r["turnover_yi"] for r in erows[-20:]) / min(20, len(erows)), 2)
        proxy_etf_latest.append(
            {
                "code": etf["code"],
                "name": etf["name"],
                "market": etf["market"],
                "weight": etf["weight"],
                "date": last_e["date"],
                "close": round_opt(last_e["close"], 3),
                "chg_pct": e_chg,
                "turnover_yi": round_opt(last_e["turnover_yi"], 2),
                "turnover_ma20_yi": e_ma20,
            }
        )

    diagnosis = build_diagnosis(latest, recent_5d_chg, recent_10d_chg)
    now_cst = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")

    dashboard = {
        "meta": {
            "generated_at_cst": now_cst,
            "target": cfg["target"],
            "latest_index_date": latest["date"],
            "latest_fund_date": fund_latest.get("date"),
            "history_start": valid_series[0]["date"],
            "history_end": valid_series[-1]["date"],
            "total_raw_days": len(series),
            "valid_days_250": len(valid_series),
            "valid_days_500": sum(1 for r in valid_series if r["composite_500"] is not None),
            "holdings_report_date": cfg["holdings_report_date"],
            "holdings_source_note": cfg["holdings_source_note"],
            "dimension_weights": dim_w,
            "thresholds": thresholds,
        },
        "latest": {
            **latest,
            "regime_250": regime_info(latest["composite_250"], thresholds),
            "regime_500": regime_info(latest["composite_500"], thresholds),
            "comp_delta_5d": comp_delta_5d,
            "index_5d_chg_pct": recent_5d_chg,
            "index_10d_chg_pct": recent_10d_chg,
            "index_20d_chg_pct": recent_20d_chg,
            "fund_latest_date": fund_latest.get("date"),
            "fund_latest_nav": fund_latest.get("nav"),
            "fund_latest_pct": fund_latest.get("pct"),
            "fund_5d_chg_pct": fund_5d,
            "recent_fund_navs": fund_rows[-8:],
        },
        "diagnosis": diagnosis,
        "valuation_anchor": dj_eva,
        "weighted_sectors": sector_latest_rows,
        "proxy_etfs": proxy_etf_latest,
        "series": valid_series,
    }

    # Export CSVs + JSON + JS
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = DATA_DIR / "daily_series.csv"
    fieldnames = list(series[0].keys())
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(series)

    sec_csv = DATA_DIR / "sector_breakdown.csv"
    if sector_latest_rows:
        with sec_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(sector_latest_rows[0].keys()))
            writer.writeheader()
            writer.writerows(sector_latest_rows)

    save_json(DATA_DIR / "fetch_meta.json", dashboard["meta"])
    save_json(DOCS_DIR / "dashboard_data.json", dashboard)
    js_path = DOCS_DIR / "dashboard_data.js"
    with js_path.open("w", encoding="utf-8") as f:
        f.write("window.__SHS_CROWDING_DATA__ = ")
        json.dump(dashboard, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    return dashboard


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 931157 / 007751 4D Crowding Monitor")
    parser.add_argument("--rebuild-only", action="store_true", help="Rebuild dashboard from cached raw JSON without network calls")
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

    lat = dashboard["latest"]
    diag = dashboard["diagnosis"]
    print("\n================ 931157 / 007751 专属拥挤度快报 ================")
    print(f"指数最新交易日: {lat['date']} | 收盘: {lat['close']} ({lat['chg_pct']:+.2f}%) | 近5日: {lat['index_5d_chg_pct']:+.2f}% | 近20日: {lat['index_20d_chg_pct']:+.2f}%")
    print(f"007751最新净值: {lat['fund_latest_date']} | {lat['fund_latest_nav']} ({lat['fund_latest_pct']:+.2f}%) | 近5日: {lat['fund_5d_chg_pct']:+.2f}%")
    print(f"综合拥挤度 (250日基线): {lat['composite_250']}% [{lat['regime_250']['label']}] (近5日变动 {lat['comp_delta_5d']:+.1f} pt)")
    if lat.get("composite_500") is not None:
        print(f"综合拥挤度 (500日基线): {lat['composite_500']}% [{lat['regime_500']['label']}]")
    print(f"  1. 交易拥挤度 (35%): {lat['dim_turnover_250']}% (成交占比 {lat['turnover_share_pct']}% / 20日均 {lat['turnover_share_ma20_pct']}%)")
    print(f"  2. 资金与行业 (25%): {lat['dim_flow_250']}% (行业加权 {lat['weighted_sector_pct_250']}% | 双ETF {lat['etf_heat_pct_250']}% | 南向 {lat['southbound_pct_250']}%)")
    print(f"  3. 估值与利差 (25%): {lat['dim_valuation_250']}% (PE {lat['pe']} | ERP {lat['erp_pct']:+.2f}% | 10Y国债 {lat['yield_10y']}%)")
    print(f"  4. 波动与斜率 (15%): {lat['dim_momvol_250']}% (60日乖离 {lat['bias60_pct']:+.2f}% | 波动率比值 {lat['vol_ratio']})")
    print(f"自动诊断: {diag['headline']}")
    print("================================================================")


if __name__ == "__main__":
    main()
