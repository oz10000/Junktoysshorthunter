#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scanner_engine.py — Motor del Scanner
======================================
Lee scanner_config.yaml, escanea activos aprobados y produce señales.

Flujo:
  1. Cargar YAML.
  2. Para cada activo con enabled=true y validation.approved=true:
     a. Descargar últimos N bars del timeframe.
     b. Calcular Dog Score (ta_engine).
     c. Si score >= threshold → aplicar mtf_filter (si está activo).
     d. Si pasa → calcular niveles entry/SL/TP (execution_engine).
     e. Emitir señal.
  3. Guardar signals_<timestamp>.json + .csv
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

try:
    import yaml as _yaml
except ImportError:
    _yaml = None
try:
    import requests as _rq
    _HAVE_RQ = True
except ImportError:
    _HAVE_RQ = False

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ta_engine import (
    compute_dog_score, compute_htf_indicators, mtf_filter_pass,
    MTF_TREND_EMA, MTF_SCORE_THRESHOLD,
)
from execution_engine import compute_signal_levels

# ═════════════════════════════════════════════════════════════════════════
# CONFIG
# ═════════════════════════════════════════════════════════════════════════
BASE_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
SIGNALS_DIR = os.path.join(BASE_DIR, "signals")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
os.makedirs(SIGNALS_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)

# Bars necesarios para Dog Score: warmup + rolling(500) + margen
BARS_NEEDED = 800

# Cap de días por timeframe para no traer todo el histórico
DAYS_CAP = {"1m": 3, "3m": 7, "5m": 14, "15m": 30, "30m": 60,
            "1h": 180, "2h": 180, "4h": 720, "6h": 720, "8h": 720,
            "12h": 720, "1d": 900}

# Defaults si el YAML está incompleto
DEFAULT_SL = {"type": "atr", "value": 2.5}
DEFAULT_TP = {"type": "rr", "value": 2.5}
DEFAULT_PL = {"enabled": False, "trigger_pct": 0.0, "offset_pct": 0.0}
DEFAULT_TRAIL = {"enabled": False, "mode": "none",
                 "activation_pct": 0.0, "dist_atr": 1.0}
DEFAULT_MTF = {"enabled": False, "mode": "none"}


# ═════════════════════════════════════════════════════════════════════════
# FETCH (mismo que lab para coherencia)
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


def fetch_binance(sym, days, interval="1h"):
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
        time.sleep(0.05)
    return _normalize(pd.DataFrame(rows))


def fetch_bybit(sym, days, interval="1h"):
    base = "https://api.bybit.com/v5/market/kline"
    iv = {"1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30",
          "1h": "60", "2h": "120", "4h": "240"}.get(interval, "60")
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
        time.sleep(0.05)
    return _normalize(pd.DataFrame(rows))


def fetch_okx(sym, days, interval="1h"):
    base = "https://www.okx.com/api/v5/market/history-candles"
    iv = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m",
          "1h": "1H", "2h": "2H", "4h": "4H"}.get(interval, "1H")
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
        time.sleep(0.08)
    return _normalize(pd.DataFrame(rows))


FETCHERS = {"binance": fetch_binance, "bybit": fetch_bybit, "okx": fetch_okx}
EXCHAIN = ["binance", "bybit", "okx"]


def fetch_data(sym, days, interval, exchange="auto"):
    cache = os.path.join(CACHE_DIR, f"{sym}_{interval}_{days}d.csv")
    if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 600:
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
            if df is not None and len(df) >= 100:
                try:
                    df.to_csv(cache, index=False)
                except Exception:
                    pass
                return df
        except Exception:
            pass
    return None


# ═════════════════════════════════════════════════════════════════════════
# UTILIDADES
# ═════════════════════════════════════════════════════════════════════════
def interval_minutes(tf):
    return {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
            "1h": 60, "2h": 120, "4h": 240, "6h": 360, "8h": 480,
            "12h": 720, "1d": 1440}.get(tf, 60)


def next_candle_close(tf, now=None):
    """Próximo cierre de vela UTC para el timeframe dado."""
    import math
    now = now or datetime.now(timezone.utc)
    minutes = interval_minutes(tf)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    total = (now - epoch).total_seconds() / 60.0
    next_total = math.ceil(total / minutes) * minutes
    return epoch + timedelta(minutes=next_total)


def get_asset_params(asset_cfg):
    """Extrae todos los parámetros con defaults seguros."""
    return {
        "timeframe": asset_cfg.get("timeframe", "1h"),
        "threshold": float(asset_cfg.get("threshold", 20.0)),
        "direction": asset_cfg.get("direction", "SHORT").upper(),
        "htf": asset_cfg.get("htf"),
        "sl": asset_cfg.get("sl") or DEFAULT_SL,
        "tp": asset_cfg.get("tp") or DEFAULT_TP,
        "profit_lock": asset_cfg.get("profit_lock") or DEFAULT_PL,
        "trailing": asset_cfg.get("trailing") or DEFAULT_TRAIL,
        "mtf_filter": asset_cfg.get("mtf_filter") or DEFAULT_MTF,
    }


# ═════════════════════════════════════════════════════════════════════════
# SCAN DE UN ACTIVO
# ═════════════════════════════════════════════════════════════════════════
def scan_asset(symbol, asset_cfg, meta, exchange="auto"):
    """Escanea un activo. Devuelve dict de señal o None."""
    params = get_asset_params(asset_cfg)
    tf = params["timeframe"]
    direction = params["direction"]
    threshold = params["threshold"]

    # Calcular días necesarios (bars * intervalo)
    bars_needed = BARS_NEEDED
    minutes_needed = bars_needed * interval_minutes(tf)
    days_needed = max(2, int(minutes_needed / 1440) + 2)
    days_cap = DAYS_CAP.get(tf, 720)
    days = min(days_needed, days_cap)

    df = fetch_data(symbol, days, tf, exchange)
    if df is None or len(df) < 100:
        return {"symbol": symbol, "timeframe": tf, "error": "no_data"}

    df = compute_dog_score(df)

    # Última vela cerrada: si el timestamp de la última vela es
    # > now - interval → aún está abierta, usamos -2
    last_ts = int(df["timestamp"].iloc[-1])
    now_ms = int(time.time() * 1000)
    bar_ms = interval_minutes(tf) * 60 * 1000
    last_closed_idx = len(df) - 1 if now_ms - last_ts > bar_ms else len(df) - 2
    if last_closed_idx < 0:
        return {"symbol": symbol, "timeframe": tf, "error": "no_bars"}

    score = float(df["score"].iloc[last_closed_idx])
    if score < threshold:
        return None

    # Filtro MTF
    mtf_cfg = params["mtf_filter"]
    if mtf_cfg.get("enabled", False) and params["htf"]:
        days_htf = min(days, DAYS_CAP.get(params["htf"], 720))
        df_htf = fetch_data(symbol, days_htf, params["htf"], exchange)
        if df_htf is not None and len(df_htf) > 50:
            df_htf = compute_htf_indicators(df_htf)
            signal_ts = int(df["timestamp"].iloc[last_closed_idx])
            if not mtf_filter_pass(signal_ts, df, df_htf, mtf_cfg,
                                   direction=direction):
                return None

    # Calcular niveles
    entry = float(df["close"].iloc[last_closed_idx])
    atr_val = float(df["atr"].iloc[last_closed_idx])
    if atr_val <= 0:
        return {"symbol": symbol, "timeframe": tf, "error": "bad_atr"}

    levels = compute_signal_levels(entry, atr_val, asset_cfg, direction=direction)

    bar_time = datetime.fromtimestamp(
        df["timestamp"].iloc[last_closed_idx] / 1000, tz=timezone.utc)

    return {
        "symbol": symbol,
        "timeframe": tf,
        "direction": direction,
        "score": round(score, 3),
        "threshold": threshold,
        "entry_price": levels["entry_price"],
        "stop_loss": levels["stop_loss"],
        "take_profit": levels["take_profit"],
        "atr": levels["atr"],
        "sl_type": levels["sl_type"],
        "sl_value": levels["sl_value"],
        "tp_type": levels["tp_type"],
        "tp_value": levels["tp_value"],
        "profit_lock": params["profit_lock"],
        "trailing": params["trailing"],
        "mtf_filter": params["mtf_filter"],
        "bar_timestamp": int(df["timestamp"].iloc[last_closed_idx]),
        "bar_time_iso": bar_time.isoformat(),
        "detected_at": datetime.now(timezone.utc).isoformat(),
    }


# ═════════════════════════════════════════════════════════════════════════
# SCAN COMPLETO
# ═════════════════════════════════════════════════════════════════════════
def run_scan(config_path="scanner_config.yaml", exchange="auto",
             output_dir=None, symbols_filter=None):
    """Ejecuta el scanner sobre todos los activos aprobados."""
    if _yaml is None:
        raise RuntimeError("PyYAML requerido")
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"No existe {config_path}")

    with open(config_path, "r", encoding="utf-8") as fh:
        cfg = _yaml.safe_load(fh) or {}

    meta = cfg.get("meta", {}) or {}
    assets = cfg.get("assets", {}) or {}

    # Filtrar activos escaneables
    targets = []
    for sym, acfg in assets.items():
        if not acfg.get("enabled", False):
            continue
        if not (acfg.get("validation") or {}).get("approved", False):
            continue
        if symbols_filter and sym.upper() not in {s.upper() for s in symbols_filter}:
            continue
        targets.append((sym, acfg))

    print(f"[Scanner] {len(targets)} activos escaneables")

    signals = []
    errors = []
    for idx, (sym, acfg) in enumerate(targets, 1):
        try:
            r = scan_asset(sym, acfg, meta, exchange=exchange)
            if r is None:
                print(f"[{idx}/{len(targets)}] {sym} — sin señal")
                continue
            if "error" in r:
                print(f"[{idx}/{len(targets)}] {sym} — {r['error']}")
                errors.append(r)
                continue
            signals.append(r)
            print(f"[{idx}/{len(targets)}] {sym} ({r['timeframe']}) — "
                  f"SEÑAL {r['direction']} score={r['score']} "
                  f"entry={r['entry_price']:.4f} SL={r['stop_loss']:.4f} "
                  f"TP={r['take_profit']:.4f}")
        except Exception as exc:
            print(f"[{idx}/{len(targets)}] {sym} — ERROR {type(exc).__name__}: {exc}")
            errors.append({"symbol": sym, "error": str(exc)})

    # Guardar
    out_dir = output_dir or SIGNALS_DIR
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config_source": config_path,
        "config_version": meta.get("version", "?"),
        "n_assets_scanned": len(targets),
        "n_signals": len(signals),
        "n_errors": len(errors),
        "signals": signals,
        "errors": errors,
    }

    json_path = os.path.join(out_dir, f"signals_{stamp}.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)

    if signals:
        csv_path = os.path.join(out_dir, f"signals_{stamp}.csv")
        pd.DataFrame(signals).to_csv(csv_path, index=False)

    print(f"\n[Scanner] Señales: {len(signals)} · Errores: {len(errors)}")
    print(f"[Scanner] → {json_path}")
    return payload
