#!/usr/bin/env python3
"""Fetch Sina Finance sector daily main-fund flows, merge locally, and build dashboard data.

Each sector's daily history is stored under ``data/history/<code>.csv`` and merged
non-destructively by ``date``. Sectors with fewer rows than ``backfill_min_rows`` (default
320) automatically fetch multiple pages (~600 trading days) so the trailing 250-day
empirical percentile is completely populated across the entire 1-year chart from day one.
Subsequent daily runs fetch only the newest ``incremental_page_size`` (default 30) trading
days per sector.

Metric fields (Sina Finance ``MoneyFlow.ssl_bkzj_zjlrqs``):
  - ``r0_net``   -> ``main_net_inflow`` (yuan, 主力/大单资金净流入额)
  - ``r0_ratio`` -> ``main_net_ratio``  (%, converted from decimal fraction)
  - ``netamount`` -> ``total_net_inflow`` (yuan, 全市场主动净流入额)
  - ``ratioamount`` -> ``total_net_ratio`` (%, converted from decimal fraction)
  - ``avg_price`` -> ``avg_price`` (板块成分股均价)
  - ``avg_changeratio`` -> ``pct_change`` (%, converted from decimal fraction)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config" / "sectors.json"
DATA_DIR = ROOT_DIR / "data"
HISTORY_DIR = DATA_DIR / "history"
SUMMARY_CSV_PATH = DATA_DIR / "latest_summary.csv"
META_JSON_PATH = DATA_DIR / "fetch_meta.json"
DOCS_DIR = ROOT_DIR / "docs"
DASHBOARD_JSON_PATH = DOCS_DIR / "dashboard_data.json"
DASHBOARD_JS_PATH = DOCS_DIR / "dashboard_data.js"

BJT = dt.timezone(dt.timedelta(hours=8))

SINA_HIST_URL = (
    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "MoneyFlow.ssl_bkzj_zjlrqs"
)

CSV_FIELDS = [
    "date",
    "code",
    "sina_id",
    "source_name",
    "main_net_inflow",
    "main_net_ratio",
    "total_net_inflow",
    "total_net_ratio",
    "avg_price",
    "pct_change",
    "turnover",
    "r0x_ratio",
]

USER_AGENTS = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
]


def now_bjt_str() -> str:
    return dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S CST")


def parse_float(raw: Any) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text in {"-", "--", "nan", "NaN", "None", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def fmt_num(val: float | None, digits: int = 2) -> str:
    if val is None:
        return ""
    return f"{val:.{digits}f}"


def is_valid_date(text: str) -> bool:
    if len(text) != 10:
        return False
    try:
        dt.date.fromisoformat(text)
        return True
    except ValueError:
        return False


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding=encoding, newline="") as fh:
        fh.write(content)
    os.replace(tmp_path, path)


def build_session(proxy: str, use_system_proxy: bool) -> requests.Session:
    session = requests.Session()
    if proxy:
        session.trust_env = False
        session.proxies = {"http": proxy, "https": proxy}
    else:
        session.trust_env = use_system_proxy
    session.headers.update(
        {
            "User-Agent": random.choice(USER_AGENTS),
            "Referer": "https://vip.stock.finance.sina.com.cn/moneyflow/",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
    )
    return session


def fetch_sina_page(
    session: requests.Session,
    sina_id: str,
    page: int,
    page_size: int,
    retries: int,
    timeout: int,
) -> list[dict[str, Any]]:
    params = {
        "page": str(page),
        "num": str(page_size),
        "sort": "opendate",
        "asc": "0",
        "bankuai": sina_id,
    }
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = session.get(SINA_HIST_URL, params=params, timeout=timeout)
            resp.raise_for_status()
            text = resp.text.strip()
            if not text or text == "null":
                return []
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError(f"Unexpected JSON payload type: {type(data).__name__}")
            return data
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries - 1:
                backoff = (2.0 * (2**attempt)) + random.uniform(0.4, 1.2)
                print(
                    f"  [retry {attempt + 1}/{retries - 1}] {sina_id} p{page}: "
                    f"{type(exc).__name__}: {exc} -> wait {backoff:.1f}s",
                    flush=True,
                )
                time.sleep(backoff)
    assert last_err is not None
    raise last_err


def fetch_sina_sector(
    session: requests.Session,
    item: dict[str, str],
    pages: int,
    page_size: int,
    retries: int,
    timeout: int,
    page_gap: float,
) -> list[dict[str, str]]:
    code = item["code"]
    sina_id = item["sina_id"]
    source_name = item["source_name"]
    by_date: dict[str, dict[str, str]] = {}

    for page in range(1, pages + 1):
        raw_list = fetch_sina_page(
            session=session,
            sina_id=sina_id,
            page=page,
            page_size=page_size,
            retries=retries,
            timeout=timeout,
        )
        if not raw_list:
            break
        for rec in raw_list:
            trade_date = str(rec.get("opendate") or "").strip()[:10]
            if not is_valid_date(trade_date):
                continue
            r0_net = parse_float(rec.get("r0_net"))
            if r0_net is None:
                continue
            r0_ratio = parse_float(rec.get("r0_ratio"))
            net_amt = parse_float(rec.get("netamount"))
            net_ratio = parse_float(rec.get("ratioamount"))
            avg_price = parse_float(rec.get("avg_price"))
            avg_chg = parse_float(rec.get("avg_changeratio"))
            turnover = parse_float(rec.get("turnover"))
            r0x_ratio = parse_float(rec.get("r0x_ratio"))
            by_date[trade_date] = {
                "date": trade_date,
                "code": code,
                "sina_id": sina_id,
                "source_name": source_name,
                "main_net_inflow": fmt_num(r0_net, 2),
                "main_net_ratio": fmt_num(r0_ratio * 100.0 if r0_ratio is not None else None, 4),
                "total_net_inflow": fmt_num(net_amt, 2),
                "total_net_ratio": fmt_num(net_ratio * 100.0 if net_ratio is not None else None, 4),
                "avg_price": fmt_num(avg_price, 4),
                "pct_change": fmt_num(avg_chg * 100.0 if avg_chg is not None else None, 2),
                "turnover": fmt_num(turnover, 3),
                "r0x_ratio": fmt_num(r0x_ratio, 3),
            }
        if len(raw_list) < page_size:
            break
        if page < pages and page_gap > 0:
            time.sleep(page_gap)

    if not by_date:
        raise ValueError(f"No valid rows returned for {sina_id}")
    return [by_date[d] for d in sorted(by_date.keys())]


def load_history_csv(code: str) -> dict[str, dict[str, str]]:
    path = HISTORY_DIR / f"{code}.csv"
    records: dict[str, dict[str, str]] = {}
    if not path.exists():
        return records
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            d = (row.get("date") or "").strip()
            if not is_valid_date(d):
                continue
            normalized = {field: (row.get(field) or "").strip() for field in CSV_FIELDS}
            normalized["code"] = code
            records[d] = normalized
    return records


def save_history_csv(code: str, records: dict[str, dict[str, str]]) -> None:
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    path = HISTORY_DIR / f"{code}.csv"
    tmp_path = path.with_suffix(".csv.tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        for d in sorted(records.keys()):
            writer.writerow(records[d])
    os.replace(tmp_path, path)


def compute_rolling_mean_and_pct(
    values: list[float | None],
    roll_window: int,
    pct_window: int,
    min_pct_samples: int,
    mean_digits: int = 3,
) -> tuple[list[float | None], list[float | None], int, int]:
    """Compute trailing rolling mean and average-tie empirical percentile (0-100)."""
    n = len(values)
    means: list[float | None] = [None] * n
    pcts: list[float | None] = [None] * n
    valid_means: list[float] = []

    for i in range(n):
        if i + 1 >= roll_window:
            slice_vals = values[i + 1 - roll_window : i + 1]
            if all(v is not None for v in slice_vals):
                cur_mean = sum(slice_vals) / roll_window  # type: ignore[arg-type]
                means[i] = round(cur_mean, mean_digits)
                valid_means.append(cur_mean)
                k = min(len(valid_means), pct_window)
                if k >= min_pct_samples:
                    window_slice = valid_means[-k:]
                    less = sum(1 for x in window_slice if x < cur_mean)
                    equal = sum(1 for x in window_slice if x == cur_mean)
                    avg_rank = less + (equal + 1.0) / 2.0
                    pcts[i] = round((avg_rank / k) * 100.0, 2)

    valid_total = len(valid_means)
    window_used = min(valid_total, pct_window)
    return means, pcts, window_used, valid_total


def compute_delta(series: list[float | None], lag: int = 5) -> float | None:
    if len(series) <= lag:
        return None
    cur = series[-1]
    prev = series[-1 - lag]
    if cur is None or prev is None:
        return None
    return round(cur - prev, 2)


def regime_label(pct: float | None) -> str:
    if pct is None:
        return "样本不足"
    if pct >= 85.0:
        return "极度拥挤"
    if pct >= 65.0:
        return "偏热"
    if pct >= 35.0:
        return "中性"
    if pct >= 15.0:
        return "偏冷"
    return "极度冷清"


def build_outputs(
    config: dict[str, Any],
    fetch_summary: dict[str, Any],
    history_chart_days: int,
) -> dict[str, Any]:
    target_window = int(config.get("target_percentile_window", 250))
    min_samples = int(config.get("min_percentile_samples", 20))
    rolling_windows = [int(w) for w in config.get("rolling_windows", [20, 10])]
    default_window = int(config.get("default_rolling_window", 20))
    default_metric = str(config.get("default_metric", "amount"))

    groups: list[str] = []
    sectors_payload: list[dict[str, Any]] = []

    for item in config["sectors"]:
        group = item["group"]
        if group not in groups:
            groups.append(group)
        code = item["code"]
        records = load_history_csv(code)
        if not records:
            continue
        dates = sorted(records.keys())
        rows = [records[d] for d in dates]

        amounts_yi: list[float | None] = []
        ratios: list[float | None] = []
        total_yi: list[float | None] = []
        prices: list[float | None] = []
        pct_changes: list[float | None] = []
        for r in rows:
            raw_main = parse_float(r.get("main_net_inflow"))
            raw_tot = parse_float(r.get("total_net_inflow"))
            amounts_yi.append(raw_main / 1e8 if raw_main is not None else None)
            ratios.append(parse_float(r.get("main_net_ratio")))
            total_yi.append(raw_tot / 1e8 if raw_tot is not None else None)
            prices.append(parse_float(r.get("avg_price")))
            pct_changes.append(parse_float(r.get("pct_change")))

        metrics: dict[str, dict[str, Any]] = {}
        series_extra: dict[str, list[float | None]] = {}
        for metric_key, raw_series, digits in (
            ("amount", amounts_yi, 2),
            ("ratio", ratios, 2),
        ):
            for w in rolling_windows:
                key = f"{metric_key}_{w}"
                means, pcts, win_used, valid_total = compute_rolling_mean_and_pct(
                    values=raw_series,
                    roll_window=w,
                    pct_window=target_window,
                    min_pct_samples=min_samples,
                    mean_digits=digits,
                )
                metrics[key] = {
                    "mean": round(means[-1], 2) if means and means[-1] is not None else None,
                    "pct": pcts[-1] if pcts else None,
                    "delta_5d": compute_delta(pcts, lag=5),
                    "window_used": win_used,
                    "valid_total": valid_total,
                    "regime": regime_label(pcts[-1] if pcts else None),
                }
                series_extra[f"{key}_mean"] = means[-history_chart_days:]
                series_extra[f"{key}_pct"] = pcts[-history_chart_days:]

        spark_src = series_extra.get("amount_20_pct") or []
        spark_clean = [v for v in spark_src if v is not None][-25:]

        latest_amt = amounts_yi[-1]
        latest_ratio = ratios[-1]
        latest_tot = total_yi[-1]
        sectors_payload.append(
            {
                "code": code,
                "sina_id": item["sina_id"],
                "name": item["name"],
                "source_name": item["source_name"],
                "group": group,
                "etf_code": item["etf_code"],
                "etf_name": item["etf_name"],
                "first_date": dates[0],
                "latest_date": dates[-1],
                "raw_days": len(dates),
                "avg_price": round(prices[-1], 2) if prices[-1] is not None else None,
                "pct_change": pct_changes[-1],
                "main_net_yi": round(latest_amt, 2) if latest_amt is not None else None,
                "main_net_ratio": round(latest_ratio, 2) if latest_ratio is not None else None,
                "total_net_yi": round(latest_tot, 2) if latest_tot is not None else None,
                "metrics": metrics,
                "sparkline_20": spark_clean,
                "series": {
                    "dates": dates[-history_chart_days:],
                    "avg_price": [
                        round(v, 2) if v is not None else None
                        for v in prices[-history_chart_days:]
                    ],
                    "pct_change": pct_changes[-history_chart_days:],
                    "amount": [
                        round(v, 2) if v is not None else None
                        for v in amounts_yi[-history_chart_days:]
                    ],
                    "ratio": [
                        round(v, 2) if v is not None else None
                        for v in ratios[-history_chart_days:]
                    ],
                    "total_amount": [
                        round(v, 2) if v is not None else None
                        for v in total_yi[-history_chart_days:]
                    ],
                    **series_extra,
                },
            }
        )

    default_key = f"{default_metric}_{default_window}"
    sectors_payload.sort(
        key=lambda s: (
            s["metrics"].get(default_key, {}).get("pct") is not None,
            s["metrics"].get(default_key, {}).get("pct") or -1.0,
        ),
        reverse=True,
    )

    latest_trade_date = max((s["latest_date"] for s in sectors_payload), default=None)
    raw_counts = [s["raw_days"] for s in sectors_payload]
    win_20_counts = [s["metrics"]["amount_20"]["window_used"] for s in sectors_payload]
    valid_20_counts = [s["metrics"]["amount_20"]["valid_total"] for s in sectors_payload]
    median_raw = int(statistics.median(raw_counts)) if raw_counts else 0
    median_win_20 = int(statistics.median(win_20_counts)) if win_20_counts else 0
    median_valid_20 = int(statistics.median(valid_20_counts)) if valid_20_counts else 0

    meta = {
        "source": "新浪财经资金流向 (r0_net / r0_ratio)",
        "generated_at_bjt": now_bjt_str(),
        "latest_trade_date": latest_trade_date,
        "target_percentile_window": target_window,
        "min_percentile_samples": min_samples,
        "rolling_windows": rolling_windows,
        "default_rolling_window": default_window,
        "default_metric": default_metric,
        "configured_count": len(config["sectors"]),
        "sector_count": len(sectors_payload),
        "median_raw_days": median_raw,
        "median_valid_20d": median_valid_20,
        "effective_20d_window": median_win_20,
        "remaining_to_250_days": max(0, target_window - median_win_20),
        "last_fetch": fetch_summary,
    }

    payload = {
        "meta": meta,
        "groups": groups,
        "sectors": sectors_payload,
    }

    summary_headers = [
        "板块标识",
        "新浪板块ID",
        "板块名称",
        "新浪原名",
        "大类",
        "代表ETF代码",
        "代表ETF名称",
        "最新日期",
        "累计原始天数",
        "板块均价",
        "平均涨跌幅(%)",
        "当日主力净流入(亿元)",
        "当日主力净占比(%)",
        "当日全资金净流入(亿元)",
        "20日均主力净流入(亿元)",
        "20日净额分位(%)",
        "20日分位5日变化",
        "分位基线天数",
        "状态标签",
        "10日均主力净流入(亿元)",
        "10日净额分位(%)",
        "20日均主力净占比(%)",
        "20日净占比分位(%)",
        "10日均主力净占比(%)",
        "10日净占比分位(%)",
    ]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_summary = SUMMARY_CSV_PATH.with_suffix(".csv.tmp")
    with tmp_summary.open("w", encoding="utf-8-sig", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(summary_headers)
        for s in sectors_payload:
            a20 = s["metrics"]["amount_20"]
            a10 = s["metrics"]["amount_10"]
            r20 = s["metrics"]["ratio_20"]
            r10 = s["metrics"]["ratio_10"]
            writer.writerow(
                [
                    s["code"],
                    s["sina_id"],
                    s["name"],
                    s["source_name"],
                    s["group"],
                    s["etf_code"],
                    s["etf_name"],
                    s["latest_date"],
                    s["raw_days"],
                    fmt_num(s["avg_price"], 2),
                    fmt_num(s["pct_change"], 2),
                    fmt_num(s["main_net_yi"], 2),
                    fmt_num(s["main_net_ratio"], 2),
                    fmt_num(s["total_net_yi"], 2),
                    fmt_num(a20["mean"], 2),
                    fmt_num(a20["pct"], 2),
                    fmt_num(a20["delta_5d"], 2),
                    a20["window_used"],
                    a20["regime"],
                    fmt_num(a10["mean"], 2),
                    fmt_num(a10["pct"], 2),
                    fmt_num(r20["mean"], 2),
                    fmt_num(r20["pct"], 2),
                    fmt_num(r10["mean"], 2),
                    fmt_num(r10["pct"], 2),
                ]
            )
    os.replace(tmp_summary, SUMMARY_CSV_PATH)

    atomic_write_text(META_JSON_PATH, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    json_blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    atomic_write_text(DASHBOARD_JSON_PATH, json_blob + "\n")
    atomic_write_text(DASHBOARD_JS_PATH, f"window.DASHBOARD_DATA = {json_blob};\n")
    return meta


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update industry ETF sector crowding dashboard.")
    parser.add_argument(
        "--rebuild-only",
        action="store_true",
        help="Skip fetching and rebuild outputs strictly from local data/history/*.csv.",
    )
    parser.add_argument(
        "--full-backfill",
        action="store_true",
        help="Force multi-page historical backfill even when local CSV already has >= 320 rows.",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Optional comma-separated sector codes to fetch (e.g. new_dzqj,hangye_ZJ66).",
    )
    parser.add_argument(
        "--delay-min",
        type=float,
        default=float(os.environ.get("REQUEST_DELAY_MIN", "0.35")),
        help="Minimum random delay in seconds between sector requests.",
    )
    parser.add_argument(
        "--delay-max",
        type=float,
        default=float(os.environ.get("REQUEST_DELAY_MAX", "0.75")),
        help="Maximum random delay in seconds between sector requests.",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=int(os.environ.get("REQUEST_RETRIES", "3")),
        help="Max attempts per page request before marking the sector failed.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(os.environ.get("REQUEST_TIMEOUT", "15")),
        help="Per-request HTTP timeout in seconds.",
    )
    parser.add_argument(
        "--max-consecutive-failures",
        type=int,
        default=int(os.environ.get("MAX_CONSECUTIVE_FAILURES", "5")),
        help="Abort early after N consecutive sector failures (0 disables).",
    )
    parser.add_argument(
        "--proxy",
        default=os.environ.get("PROXY_URL", "").strip(),
        help="Optional explicit HTTP/SOCKS proxy URL.",
    )
    parser.add_argument(
        "--use-system-proxy",
        action="store_true",
        default=os.environ.get("USE_SYSTEM_PROXY", "").lower() in {"1", "true", "yes"},
        help="Respect OS/env HTTP_PROXY and HTTPS_PROXY settings when --proxy is unset.",
    )
    parser.add_argument(
        "--min-success-ratio",
        type=float,
        default=float(os.environ.get("MIN_SUCCESS_RATIO", "0.5")),
        help="Minimum share of attempted sectors required to exit 0 (default: 0.5).",
    )
    parser.add_argument(
        "--history-chart-days",
        type=int,
        default=260,
        help="Maximum trading days exported per sector to docs/dashboard_data.js.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    sectors = config["sectors"]
    backfill_min_rows = int(config.get("backfill_min_rows", 320))
    backfill_pages = int(config.get("backfill_pages", 2))
    backfill_page_size = int(config.get("backfill_page_size", 300))
    incremental_page_size = int(config.get("incremental_page_size", 30))

    if args.only.strip():
        wanted = {code.strip() for code in args.only.split(",") if code.strip()}
        target_sectors = [
            s for s in sectors if s["code"] in wanted or s["sina_id"] in wanted
        ]
    else:
        target_sectors = sectors

    if args.rebuild_only:
        fetch_summary = {
            "mode": "rebuild_only",
            "provider": "local_csv",
            "status": "ok",
            "attempted": 0,
            "succeeded": 0,
            "failed": 0,
            "aborted_early": False,
            "added_rows": 0,
            "failed_codes": [],
            "timestamp_bjt": now_bjt_str(),
        }
        meta = build_outputs(config, fetch_summary, args.history_chart_days)
        print(
            f"[rebuild] sectors={meta['sector_count']}/{meta['configured_count']} "
            f"latest={meta['latest_trade_date']} window={meta['effective_20d_window']}/"
            f"{meta['target_percentile_window']}"
        )
        return 0

    succeeded = 0
    consecutive_failures = 0
    aborted_early = False
    failed_entries: list[dict[str, str]] = []
    added_rows_total = 0
    delay_low = max(0.0, min(args.delay_min, args.delay_max))
    delay_high = max(delay_low, args.delay_max)

    print(
        f"[start] provider=sina_moneyflow sectors={len(target_sectors)} "
        f"delay={delay_low:.2f}-{delay_high:.2f}s "
        f"proxy={'custom' if args.proxy else ('system' if args.use_system_proxy else 'direct')}",
        flush=True,
    )

    session = build_session(proxy=args.proxy, use_system_proxy=args.use_system_proxy)
    try:
        for idx, item in enumerate(target_sectors, start=1):
            code = item["code"]
            name = item["name"]
            existing = load_history_csv(code)
            need_backfill = args.full_backfill or len(existing) < backfill_min_rows
            pages = backfill_pages if need_backfill else 1
            page_size = backfill_page_size if need_backfill else incremental_page_size
            tag = "BACKFILL" if need_backfill else "INCR"
            try:
                fresh_rows = fetch_sina_sector(
                    session=session,
                    item=item,
                    pages=pages,
                    page_size=page_size,
                    retries=args.retries,
                    timeout=args.timeout,
                    page_gap=random.uniform(delay_low, delay_high) * 0.7,
                )
                before_count = len(existing)
                for row in fresh_rows:
                    existing[row["date"]] = row
                save_history_csv(code, existing)
                added = len(existing) - before_count
                added_rows_total += added
                succeeded += 1
                consecutive_failures = 0
                print(
                    f"[{idx:02d}/{len(target_sectors):02d}] OK   {tag:8s} {code:12s} {name} "
                    f"fetched={len(fresh_rows)} total={len(existing)} (+{added}) "
                    f"range={fresh_rows[0]['date']}..{fresh_rows[-1]['date']}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001
                err_msg = f"{type(exc).__name__}: {exc}"
                failed_entries.append({"code": code, "name": name, "error": err_msg[:220]})
                consecutive_failures += 1
                print(
                    f"[{idx:02d}/{len(target_sectors):02d}] FAIL {tag:8s} {code:12s} {name} -> {err_msg}",
                    flush=True,
                )
                if (
                    args.max_consecutive_failures > 0
                    and consecutive_failures >= args.max_consecutive_failures
                    and idx < len(target_sectors)
                ):
                    aborted_early = True
                    print(
                        f"[abort] {consecutive_failures} consecutive failures; stopping early.",
                        file=sys.stderr,
                        flush=True,
                    )
                    break

            if idx < len(target_sectors):
                time.sleep(random.uniform(delay_low, delay_high))
    finally:
        session.close()

    attempted = len(target_sectors)
    ratio = (succeeded / attempted) if attempted else 0.0
    if succeeded == 0:
        status = "failed"
    elif failed_entries:
        status = "partial"
    else:
        status = "ok"

    fetch_summary = {
        "mode": "full_backfill" if args.full_backfill else "auto",
        "provider": "sina_moneyflow",
        "status": status,
        "attempted": attempted,
        "succeeded": succeeded,
        "failed": len(failed_entries),
        "aborted_early": aborted_early,
        "added_rows": added_rows_total,
        "failed_codes": [f"{e['code']}({e['name']})" for e in failed_entries],
        "timestamp_bjt": now_bjt_str(),
    }

    has_any_history = any(HISTORY_DIR.glob("*.csv")) if HISTORY_DIR.exists() else False
    if succeeded > 0 or not DASHBOARD_JS_PATH.exists():
        meta = build_outputs(config, fetch_summary, args.history_chart_days)
        print(
            f"[done] status={status} ok={succeeded}/{attempted} added_rows={added_rows_total} "
            f"latest={meta['latest_trade_date']} median_raw={meta['median_raw_days']} "
            f"window={meta['effective_20d_window']}/{meta['target_percentile_window']}",
            flush=True,
        )
    else:
        print(
            f"[done] status=failed ok=0/{attempted}; existing dashboard untouched "
            f"(has_any_history={has_any_history}).",
            flush=True,
        )
        if META_JSON_PATH.exists():
            prev_meta = json.loads(META_JSON_PATH.read_text(encoding="utf-8"))
            prev_meta["last_fetch"] = fetch_summary
            atomic_write_text(
                META_JSON_PATH, json.dumps(prev_meta, ensure_ascii=False, indent=2) + "\n"
            )

    if attempted > 0 and ratio < args.min_success_ratio:
        print(
            f"[error] success ratio {ratio:.1%} is below threshold {args.min_success_ratio:.1%}.",
            file=sys.stderr,
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
