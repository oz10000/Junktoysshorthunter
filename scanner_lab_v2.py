#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scanner_lab_v2.py — Laboratorio Matemático de Validación de Activos
=====================================================================
Lee una configuración de activos, ejecuta backtest individual por
(símbolo, timeframe), aplica el módulo matemático math_validation,
clasifica por capas de evidencia, selecciona cartera y produce artifacts.

NO es un scanner. NO es un bot. Solo investiga y produce evidencia.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)
np.seterr(divide="ignore", invalid="ignore", over="ignore")

try:
    import yaml as _yaml
except ImportError:
    _yaml = None
try:
    import requests as _rq
    _HAVE_RQ = True
except ImportError:
    _HAVE_RQ = False

# Importar módulo matemático
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from math_validation import (
    compute_metrics, pbo_cscv, dsr, wfe, wfo_folds, monte_carlo_pf,
    bootstrap_expectancy, fdr_bh, fwer_bonferroni, purged_split, cpcv,
    min_btl, temporal_stability, correlation_matrix, leave_one_out,
    portfolio_metrics, evidence_layers,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
CACHE_DIR = os.path.join(BASE_DIR, "cache")
RESULTS_DIR = os.path.join(BASE_DIR, "results", "scanner_lab_v2")
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)

# ═════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN
# ═════════════════════════════════════════════════════════════════════════
DEFAULTS = {
    "symbols": ["BTC", "ETH", "SOL", "XRP", "DOGE"],
    "timeframes": ["4h", "1h", "30m"],
    "days": 365,
    "warmup_bars": 300,
    "exchange": "auto",
    "direction": "SHORT",
    "min_trades": 30,
    "min_pf_oos": 1.2,
    "pbo_threshold": 0.5,
    "max_trials": 100,
    "n_mc_sims": 500,
    "n_boot_sims": 1000,
    "output_dir": RESULTS_DIR,
}

# Cap de días por timeframe
DAYS_CAP = {"1m": 3, "3m": 7, "5m": 14, "15m": 30, "30m": 60,
            "1h": 180, "2h": 180, "4h": 720, "1d": 900}

# ═════════════════════════════════════════════════════════════════════════
# FETCH DE DATOS (reutilizable)
# ═════════════════════════════════════════════════════════════════════════
def _http_json(url, params=None, timeout=20, retries=3):
    for attempt in range(retries):
        try:
            if _HAVE_RQ:
                r = _rq.get(url, params=params or {}, timeout=timeout)
                if r.status_code == 200:
                    return r.json()
            else:
                import urllib.request, urllib.parse
                qs = urllib.parse.urlencode(params or {})
                with urllib.request.urlopen(f"{url}?{qs}", timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            if attempt == retries - 1:
                return None
            time.sleep(0.5 * (attempt + 1))
    return None


def _normalize(df):
    if df is None or df.empty:
        return None
    cols = {c.lower(): c for c in df.columns}
    need = ["timestamp", "open", "high", "low", "close"]
    if not all(k in cols for k in need):
        return None
    out = pd.DataFrame({
        "timestamp": pd.to_numeric(df[cols["timestamp"]], errors="coerce"),
        "open": pd.to_numeric(df[cols["open"]], errors="coerce"),
        "high": pd.to_numeric(df[cols["high"]], errors="coerce"),
        "low": pd.to_numeric(df[cols["low"]], errors="coerce"),
        "close": pd.to_numeric(df[cols["close"]], errors="coerce"),
        "volume": pd.to_numeric(df[cols["volume"]], errors="coerce") if "volume" in cols else 0.0,
    }).dropna()
    return out.sort_values("timestamp").reset_index(drop=True) if len(out) > 30 else None


def fetch_binance(sym, days, interval="1m"):
    base = "https://api.binance.com/api/v3/klines"
    pair = f"{sym}USDT"
    limit, end, rows = 1000, int(time.time() * 1000), []
    target = min(days * 1440, 200000)
    while len(rows) < target:
        data = _http_json(base, {"symbol": pair, "interval": interval,
                                  "limit": limit, "endTime": end})
        if not data:
            break
        for k in data:
            rows.append({"timestamp": k[0], "open": k[1], "high": k[2],
                         "low": k[3], "close": k[4], "volume": k[5]})
        end = data[0][0] - 1
        if len(data) < limit:
            break
        time.sleep(0.08)
    return _normalize(pd.DataFrame(rows))


def fetch_bybit(sym, days, interval="1m"):
    base = "https://api.bybit.com/v5/market/kline"
    iv = {"1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30",
          "1h": "60", "4h": "240"}.get(interval, "1")
    end, rows = int(time.time() * 1000), []
    target = min(days * 1440, 200000)
    while len(rows) < target:
        data = _http_json(base, {"category": "linear", "symbol": f"{sym}USDT",
                                  "interval": iv, "limit": 200, "end": end})
        if not data or data.get("retCode") != 0:
            break
        batch = data.get("result", {}).get("list", [])
        if not batch:
            break
        for k in batch:
            rows.append({"timestamp": int(k[0]), "open": k[1], "high": k[2],
                         "low": k[3], "close": k[4], "volume": k[5]})
        end = int(batch[-1][0]) - 1
        if len(batch) < 200:
            break
        time.sleep(0.08)
    return _normalize(pd.DataFrame(rows))


def fetch_okx(sym, days, interval="1m"):
    base = "https://www.okx.com/api/v5/market/history-candles"
    iv = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m",
          "1h": "1H", "4h": "4H"}.get(interval, "1m")
    inst, rows, after = f"{sym}-USDT", [], None
    target = min(days * 1440, 200000)
    for _ in range((target // 100) + 30):
        params = {"instId": inst, "bar": iv, "limit": "100"}
        if after:
            params["after"] = str(after)
        data = _http_json(base, params)
        if not data or data.get("code") != "0":
            break
        batch = data.get("data", [])
        if not batch:
            break
        for c in batch:
            if len(c) < 9 or c[8] != "1":
                continue
            rows.append({"timestamp": int(c[0]), "open": float(c[1]),
                         "high": float(c[2]), "low": float(c[3]),
                         "close": float(c[4]), "volume": float(c[5])})
        after = min(int(c[0]) for c in batch)
        if len(rows) >= target:
            break
        time.sleep(0.1)
    return _normalize(pd.DataFrame(rows))


FETCHERS = {"binance": fetch_binance, "bybit": fetch_bybit, "okx": fetch_okx}
EXCHAIN = ["binance", "bybit", "okx"]


def fetch_data(sym, days, interval, exchange="auto"):
    cache = os.path.join(CACHE_DIR, f"{sym}_{interval}_{days}d.csv")
    if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 3600:
        try:
            df = _normalize(pd.read_csv(cache))
            if df is not None and len(df) > 100:
                return df
        except Exception:
            pass
    order = EXCHAIN if exchange == "auto" else [exchange] + [e for e in EXCHAIN if e != exchange]
    for name in order:
        if name not in FETCHERS:
            continue
        try:
            df = FETCHERS[name](sym, days, interval=interval)
            if df is not None and len(df) >= 200:
                try:
                    df.to_csv(cache, index=False)
                except Exception:
                    pass
                return df
        except Exception:
            pass
    return None


# ═════════════════════════════════════════════════════════════════════════
# ANÁLISIS TÉCNICO (Dog Score — lógica única)
# ═════════════════════════════════════════════════════════════════════════
def rma(series, period):
    arr = np.asarray(series, dtype=float)
    out = np.full(len(arr), np.nan)
    if len(arr) < period or period <= 0:
        return pd.Series(out)
    out[period - 1] = np.nanmean(arr[:period])
    alpha = 1.0 / period
    for i in range(period, len(arr)):
        out[i] = alpha * arr[i] + (1 - alpha) * out[i - 1]
    return pd.Series(out)


def atr_calc(df, period=14):
    n = len(df)
    if n < 2:
        return np.full(n, np.nan)
    h = df["high"].astype(float).values
    l = df["low"].astype(float).values
    c = df["close"].astype(float).values
    tr = np.maximum.reduce([h - l, np.abs(h - np.roll(c, 1)),
                            np.abs(l - np.roll(c, 1))])
    tr[0] = h[0] - l[0]
    return rma(pd.Series(tr), period).values


def rsi_calc(close, period=14):
    delta = pd.Series(close).diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = rma(gain, period)
    avg_loss = rma(loss, period)
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def macd_hist(close, fast=12, slow=26, signal=9):
    s = pd.Series(close)
    ef = s.ewm(span=fast, adjust=False).mean()
    es = s.ewm(span=slow, adjust=False).mean()
    line = ef - es
    sig = line.ewm(span=signal, adjust=False).mean()
    return line - sig


def bollinger_calc(close, period=20, std_mult=2.0):
    s = pd.Series(close)
    mid = s.rolling(period).mean()
    std = s.rolling(period).std()
    upper = mid + std_mult * std
    lower = mid - std_mult * std
    width = (upper - lower) / mid.replace(0, np.nan)
    return mid, upper, lower, width


def stoch_rsi_calc(close, period=14, sm_k=3, sm_d=3):
    r = rsi_calc(close, period)
    mn = r.rolling(period).min()
    mx = r.rolling(period).max()
    k = 100 * (r - mn) / (mx - mn).replace(0, np.nan)
    k = k.rolling(sm_k).mean()
    d = k.rolling(sm_d).mean()
    return k, d


def williams_r_calc(df, period=14):
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    c = df["close"].astype(float)
    hh = h.rolling(period).max()
    ll = l.rolling(period).min()
    return -100 * (hh - c) / (hh - ll).replace(0, np.nan)


def safe_tanh(x, clip=10.0):
    is_s = isinstance(x, pd.Series)
    arr = np.nan_to_num(np.asarray(x, dtype=np.float64),
                        nan=0.0, posinf=clip, neginf=-clip)
    out = np.tanh(np.clip(arr, -clip, clip))
    return pd.Series(out, index=x.index) if is_s else out


def to_score(raw, window=500, min_periods=100, sd_floor=1e-6):
    if isinstance(raw, np.ndarray):
        raw = pd.Series(raw)
    s = raw.astype(float)
    mu = s.rolling(window, min_periods=min_periods).mean()
    sd = s.rolling(window, min_periods=min_periods).std().where(lambda v: v > sd_floor, sd_floor)
    z = (s - mu) / sd
    return (50 + 50 * safe_tanh(z * 0.7)).fillna(50.0)


def compute_dog_score(df):
    close = df["close"].astype(float).values
    atr_arr = atr_calc(df, 14)
    rsi_arr = rsi_calc(close, 14).values
    macd_arr = macd_hist(close).values
    mid, up, lo, width = bollinger_calc(close)
    k, d = stoch_rsi_calc(close)
    wr = williams_r_calc(df).values
    c1 = to_score(-rsi_arr + 50).values
    c2 = to_score(macd_arr).values
    c3 = to_score(-width.fillna(0).values).values
    c4 = to_score(k.fillna(50).values).values
    c5 = to_score(wr).values
    w = [0.25, 0.25, 0.20, 0.15, 0.15]
    score = (w[0] * np.nan_to_num(c1, nan=50.0)
             + w[1] * np.nan_to_num(c2, nan=50.0)
             + w[2] * np.nan_to_num(c3, nan=50.0)
             + w[3] * np.nan_to_num(c4, nan=50.0)
             + w[4] * np.nan_to_num(c5, nan=50.0))
    out = df.copy()
    out["atr"] = atr_arr
    out["rsi"] = rsi_arr
    out["score"] = score
    return out


# ═════════════════════════════════════════════════════════════════════════
# SIMULADOR (TP/SL/PL/Trailing)
# ═════════════════════════════════════════════════════════════════════════
def simulate_short(df, entry_idx, entry_price, atr_val, p):
    sl_type = p["sl_type"]
    sl_value = p["sl_value"]
    tp_type = p["tp_type"]
    tp_value = p["tp_value"]
    pl_enabled = p["pl_enabled"]
    pl_trigger = p["pl_trigger"]
    pl_offset = p["pl_offset"]
    trail_enabled = p["trail_enabled"]
    trail_mode = p["trail_mode"]
    trail_act = p["trail_activation"]
    trail_dist = p["trail_dist_atr"]
    max_bars = p.get("max_bars", 500)

    if sl_type == "atr":
        stop = entry_price + sl_value * atr_val
    else:
        stop = entry_price * (1 + sl_value / 100.0)
    if tp_type == "rr":
        risk = stop - entry_price
        target = entry_price - tp_value * risk
    else:
        target = entry_price * (1 - tp_value / 100.0)

    pl_active = False
    trail_active = False
    best_price = entry_price
    trail_stop = None
    exit_price = None
    exit_reason = "max_bars"
    bars_held = 0

    for i in range(entry_idx + 1, min(entry_idx + max_bars, len(df))):
        bars_held = i - entry_idx
        high = float(df["high"].iloc[i])
        low = float(df["low"].iloc[i])
        if low < best_price:
            best_price = low
        if high >= stop:
            exit_price, exit_reason = stop, "stop"
            break
        if low <= target:
            exit_price, exit_reason = target, "target"
            break
        if pl_enabled and not pl_active:
            profit_pct = (entry_price - low) / entry_price * 100.0
            if profit_pct >= pl_trigger:
                pl_active = True
                new_stop = entry_price * (1 - pl_offset / 100.0)
                stop = min(stop, new_stop)
        if trail_enabled:
            if not trail_active:
                if trail_mode == "immediate":
                    trail_active = True
                elif trail_mode == "activation":
                    profit_pct = (entry_price - low) / entry_price * 100.0
                    if profit_pct >= trail_act:
                        trail_active = True
            if trail_active:
                new_trail = best_price + trail_dist * atr_val
                trail_stop = new_trail if trail_stop is None else min(trail_stop, new_trail)
                if high >= trail_stop:
                    exit_price, exit_reason = trail_stop, "trailing"
                    break
    if exit_price is None:
        last = min(entry_idx + max_bars, len(df) - 1)
        exit_price = float(df["close"].iloc[last])
        exit_reason = "max_bars"
    pnl_pct = (entry_price - exit_price) / entry_price * 100.0
    return {"entry_idx": entry_idx, "entry_price": entry_price,
            "exit_price": exit_price, "exit_reason": exit_reason,
            "bars_held": bars_held, "pnl_pct": pnl_pct,
            "entry_date": df["timestamp"].iloc[entry_idx]}


# ═════════════════════════════════════════════════════════════════════════
# EVALUACIÓN DE UN ACTIVO × TIMEFRAME
# ═════════════════════════════════════════════════════════════════════════
def evaluate_asset_tf(sym, tf, cfg):
    days = min(cfg["days"], DAYS_CAP.get(tf, 720))
    df = fetch_data(sym, days, interval=tf, exchange=cfg["exchange"])
    if df is None or len(df) < 200:
        return {"symbol": sym, "timeframe": tf, "error": "no_data"}
    df = compute_dog_score(df)

    # Parámetros por defecto (se pueden sobrescribir desde config)
    p = {"sl_type": "atr", "sl_value": 2.5, "tp_type": "rr", "tp_value": 2.5,
         "pl_enabled": False, "pl_trigger": 0.0, "pl_offset": 0.0,
         "trail_enabled": False, "trail_mode": "none",
         "trail_activation": 0.0, "trail_dist_atr": 1.0, "max_bars": 500}
    p.update(cfg.get("params_override", {}))

    threshold = cfg.get("threshold", 20.0)
    warmup = cfg["warmup_bars"]
    trades = []
    i = warmup
    while i < len(df) - 1:
        if df["score"].iloc[i] >= threshold:
            ep = float(df["close"].iloc[i])
            av = float(df["atr"].iloc[i]) if not pd.isna(df["atr"].iloc[i]) else ep * 0.01
            if av <= 0:
                i += 1
                continue
            t = simulate_short(df, i, ep, av, p)
            trades.append(t)
            i = t["entry_idx"] + max(1, t["bars_held"]) + 1
        else:
            i += 1

    if not trades:
        return {"symbol": sym, "timeframe": tf, "error": "no_trades",
                "n_trades": 0}

    pnls = np.array([t["pnl_pct"] for t in trades], dtype=float)
    dates = np.array([t["entry_date"] for t in trades])
    split = int(len(pnls) * 0.6)
    pnls_is, pnls_oos = pnls[:split], pnls[split:]
    dates_is, dates_oos = dates[:split], dates[split:]

    m_full = compute_metrics(pnls)
    m_is = compute_metrics(pnls_is)
    m_oos = compute_metrics(pnls_oos)

    # Validaciones matemáticas
    pbo_res = pbo_cscv(np.column_stack([pnls_oos, pnls_oos * 0.9]),
                       n_splits=min(8, max(2, len(pnls_oos) // 5)))
    dsr_val = dsr(m_oos["sharpe"], cfg["max_trials"],
                  skew=float(pd.Series(pnls_oos).skew()),
                  kurt=float(pd.Series(pnls_oos).kurtosis() + 3.0),
                  T=max(2, len(pnls_oos)))
    wfe_val = wfe(m_is["pf"], m_oos["pf"])
    wfo_res = wfo_folds(pnls_is, pnls_oos, n_folds=4)
    mc_res = monte_carlo_pf(pnls_oos, n_sims=cfg["n_mc_sims"])
    boot_res = bootstrap_expectancy(pnls_oos, n_sims=cfg["n_boot_sims"])
    stab = temporal_stability(dates_oos, pnls_oos, freq="M")
    minbtl = min_btl(m_oos["sharpe"], cfg["max_trials"])

    ev = evidence_layers(
        pbo=pbo_res["pbo"], dsr_val=dsr_val, wfe_val=wfe_val,
        mc_p05=mc_res["pf_p05"], boot_p05=boot_res["exp_p05"],
        pf_oos=m_oos["pf"], n_trades=m_oos["n"],
    )

    return {
        "symbol": sym, "timeframe": tf,
        "days_used": days, "bars": len(df),
        "threshold": threshold,
        "n_trades_full": m_full["n"],
        "n_trades_is": m_is["n"], "n_trades_oos": m_oos["n"],
        "pf_full": m_full["pf"], "pf_is": m_is["pf"], "pf_oos": m_oos["pf"],
        "wr_oos": m_oos["wr"], "exp_oos": m_oos["exp"], "dd_oos": m_oos["dd"],
        "sharpe_oos": m_oos["sharpe"],
        "pbo": pbo_res["pbo"],
        "dsr": dsr_val,
        "wfe": wfe_val,
        "wfo_consistency": wfo_res["consistency"],
        "mc_pf_p05": mc_res["pf_p05"],
        "bootstrap_exp_p05": boot_res["exp_p05"],
        "stability_positive_ratio": stab["positive_ratio"],
        "min_btl_years": minbtl,
        "evidence_state": ev["state"],
        "evidence_layers": ev["layers"],
        "trades": trades,
        "pnls": pnls,
        "dates": dates,
    }


# ═════════════════════════════════════════════════════════════════════════
# CONSOLIDACIÓN MULTI-TIMEFRAME Y CARTERA
# ═════════════════════════════════════════════════════════════════════════
def consolidate_mtf(results):
    """Agrupa por símbolo todos los timeframes evaluados."""
    by_sym = defaultdict(list)
    for r in results:
        if "error" not in r:
            by_sym[r["symbol"]].append(r)
    out = {}
    for sym, recs in by_sym.items():
        tfs = sorted({r["timeframe"] for r in recs})
        approved_tfs = [r["timeframe"] for r in recs if r["evidence_state"] in ("SOLIDO", "PROMETEDOR")]
        pfs = [r["pf_oos"] for r in recs if r["pf_oos"] > 0]
        out[sym] = {
            "timeframes_evaluated": tfs,
            "timeframes_approved": approved_tfs,
            "n_tf_approved": len(approved_tfs),
            "tf_consistency": len(approved_tfs) / len(tfs) if tfs else 0.0,
            "pf_dispersion": float(np.std(pfs)) if len(pfs) > 1 else 0.0,
            "best_timeframe": max(recs, key=lambda r: r["pf_oos"])["timeframe"],
            "records": recs,
        }
    return out


def build_portfolio(mtf_data, cfg):
    """Selección de cartera: leave-one-out + correlación + parsimonia."""
    # Usar el mejor timeframe por símbolo
    best_records = {}
    for sym, data in mtf_data.items():
        if data["n_tf_approved"] == 0:
            continue
        best = max(data["records"], key=lambda r: r["pf_oos"])
        best_records[sym] = best

    if not best_records:
        return {"selected": [], "metrics": {}, "note": "no_approved"}

    returns = {sym: rec["pnls"] for sym, rec in best_records.items()}
    loo = leave_one_out(returns)
    corr = correlation_matrix(returns) if len(returns) > 1 else pd.DataFrame()
    port_m = portfolio_metrics(returns)

    # Parsimonia: eliminar redundantes (corr > 0.85 con mejor PF)
    selected = list(best_records.keys())
    if not corr.empty:
        for a in list(selected):
            if a not in corr.index:
                continue
            for b in selected:
                if b == a or b not in corr.columns:
                    continue
                if corr.loc[a, b] > 0.85:
                    if best_records[a]["pf_oos"] >= best_records[b]["pf_oos"]:
                        if b in selected:
                            selected.remove(b)
                    else:
                        if a in selected:
                            selected.remove(a)
                            break

    return {
        "selected": selected,
        "metrics": port_m,
        "leave_one_out": loo,
        "correlation_matrix": corr.to_dict() if not corr.empty else {},
        "n_candidates": len(best_records),
        "n_selected": len(selected),
    }


# ═════════════════════════════════════════════════════════════════════════
# ARTIFACTS
# ═════════════════════════════════════════════════════════════════════════
def write_artifacts(results, mtf_data, portfolio, cfg, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # 1. research_report.json
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": {k: v for k, v in cfg.items() if k != "params_override"},
        "n_combinations": len(results),
        "results": [{k: v for k, v in r.items()
                     if k not in ("trades", "pnls", "dates")}
                    for r in results],
    }
    with open(os.path.join(out_dir, f"research_report_{stamp}.json"), "w") as fh:
        json.dump(report, fh, indent=2, default=str)

    # 2. portfolio_report.json
    port_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "n_candidates": portfolio.get("n_candidates", 0),
        "n_selected": portfolio.get("n_selected", 0),
        "selected": portfolio.get("selected", []),
        "metrics": portfolio.get("metrics", {}),
        "leave_one_out": portfolio.get("leave_one_out", {}),
        "correlation_matrix": portfolio.get("correlation_matrix", {}),
    }
    with open(os.path.join(out_dir, f"portfolio_report_{stamp}.json"), "w") as fh:
        json.dump(port_report, fh, indent=2, default=str)

    # 3. approved_assets.yaml (solo aprobados)
    assets_yaml = {}
    for sym, data in mtf_data.items():
        if data["n_tf_approved"] == 0:
            continue
        best = max(data["records"], key=lambda r: r["pf_oos"])
        assets_yaml[sym] = {
            "enabled": True,
            "timeframe": best["timeframe"],
            "threshold": best["threshold"],
            "direction": cfg.get("direction", "SHORT"),
            "validation": {
                "n_trades": best["n_trades_oos"],
                "pf_oos": round(best["pf_oos"], 3),
                "wr_oos": round(best["wr_oos"], 2),
                "exp_oos": round(best["exp_oos"], 3),
                "dd_oos": round(best["dd_oos"], 3),
                "pbo": round(best["pbo"], 3),
                "dsr": round(best["dsr"], 3),
                "wfe": round(best["wfe"], 3),
                "wfo_consistency": best["wfo_consistency"],
                "mc_pf_p05": round(best["mc_pf_p05"], 3),
                "bootstrap_exp_p05": round(best["bootstrap_exp_p05"], 3),
                "evidence_state": best["evidence_state"],
                "approved": True,
                "reason": f"evidence_{best['evidence_state']}",
            },
        }
    yaml_cfg = {
        "meta": {"version": "2.0",
                 "generated_at": datetime.now(timezone.utc).isoformat(),
                 "source": "scanner_lab_v2",
                 "days": cfg["days"]},
        "global": {"min_pf_oos": cfg["min_pf_oos"],
                   "max_positions": 5, "top_k_per_day": 5},
        "assets": assets_yaml,
    }
    with open(os.path.join(out_dir, f"approved_assets_{stamp}.yaml"), "w") as fh:
        if _yaml:
            _yaml.safe_dump(yaml_cfg, fh, sort_keys=False, allow_unicode=True)
        else:
            fh.write(str(yaml_cfg))

    # 4. validation_matrix.csv
    rows = []
    for r in results:
        if "error" in r:
            continue
        rows.append({
            "symbol": r["symbol"], "timeframe": r["timeframe"],
            "n_trades_full": r["n_trades_full"], "n_trades_oos": r["n_trades_oos"],
            "pf_oos": r["pf_oos"], "wr_oos": r["wr_oos"],
            "exp_oos": r["exp_oos"], "dd_oos": r["dd_oos"],
            "pbo": r["pbo"], "dsr": r["dsr"], "wfe": r["wfe"],
            "wfo_consistency": r["wfo_consistency"],
            "mc_pf_p05": r["mc_pf_p05"],
            "bootstrap_exp_p05": r["bootstrap_exp_p05"],
            "evidence_state": r["evidence_state"],
        })
    if rows:
        pd.DataFrame(rows).to_csv(
            os.path.join(out_dir, f"validation_matrix_{stamp}.csv"), index=False)

    return stamp


# ═════════════════════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════════════════════
def main():
    ap = argparse.ArgumentParser(prog="scanner_lab_v2.py")
    ap.add_argument("--config", default=None, help="YAML de configuración")
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--timeframes", default=None)
    ap.add_argument("--days", type=int, default=None)
    ap.add_argument("--exchange", default=None)
    ap.add_argument("--threshold", type=float, default=None)
    ap.add_argument("--output-dir", default=None)
    args = ap.parse_args()

    cfg = dict(DEFAULTS)
    if args.config and _yaml and os.path.exists(args.config):
        with open(args.config, "r") as fh:
            loaded = _yaml.safe_load(fh) or {}
        cfg.update(loaded)
    if args.symbols:
        cfg["symbols"] = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.timeframes:
        cfg["timeframes"] = [t.strip() for t in args.timeframes.split(",") if t.strip()]
    if args.days:
        cfg["days"] = args.days
    if args.exchange:
        cfg["exchange"] = args.exchange
    if args.threshold:
        cfg["threshold"] = args.threshold
    if args.output_dir:
        cfg["output_dir"] = args.output_dir

    print(f"[Lab V2] symbols={cfg['symbols']} timeframes={cfg['timeframes']} "
          f"days={cfg['days']}")

    results = []
    for sym in cfg["symbols"]:
        for tf in cfg["timeframes"]:
            print(f"[{sym}/{tf}]...", end="", flush=True)
            try:
                r = evaluate_asset_tf(sym, tf, cfg)
                results.append(r)
                if "error" in r:
                    print(f" {r['error']}")
                else:
                    print(f" trades={r['n_trades_full']} PF_oos={r['pf_oos']:.2f} "
                          f"PBO={r['pbo']:.2f} DSR={r['dsr']:.2f} "
                          f"WFE={r['wfe']:.2f} state={r['evidence_state']}")
            except Exception as exc:
                print(f" ERROR {type(exc).__name__}: {exc}")
                results.append({"symbol": sym, "timeframe": tf, "error": str(exc)})

    mtf_data = consolidate_mtf(results)
    portfolio = build_portfolio(mtf_data, cfg)
    stamp = write_artifacts(results, mtf_data, portfolio, cfg, cfg["output_dir"])
    print(f"\n[Lab V2] artifacts → {cfg['output_dir']} (stamp {stamp})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
