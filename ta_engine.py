#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ta_engine.py — Motor de Análisis Técnico (Dog Score)
=====================================================
Implementación CANÓNICA del Dog Score y los indicadores base.

Debe ser importado por:
  · scanner_lab_v2.py  (para garantizar coherencia lab ↔ scanner)
  · scanner_engine.py  (para el scanner de producción)

Única fuente de verdad para indicadores y score.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

# Pesos del Dog Score (5 componentes)
DOG_SCORE_WEIGHTS = [0.25, 0.25, 0.20, 0.15, 0.15]
DOG_SCORE_TANH_SLOPE = 0.7
DOG_SCORE_WINDOW = 500
DOG_SCORE_MIN_PERIODS = 100

# MTF filter (configurables)
MTF_TREND_EMA = 200
MTF_SCORE_THRESHOLD = 50.0


# ═════════════════════════════════════════════════════════════════════════
# INDICADORES BASE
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


def to_score(raw, window=DOG_SCORE_WINDOW, min_periods=DOG_SCORE_MIN_PERIODS,
             sd_floor=1e-6):
    if isinstance(raw, np.ndarray):
        raw = pd.Series(raw)
    s = raw.astype(float)
    mu = s.rolling(window, min_periods=min_periods).mean()
    sd = s.rolling(window, min_periods=min_periods).std().where(
        lambda v: v > sd_floor, sd_floor)
    z = (s - mu) / sd
    return (50 + 50 * safe_tanh(z * DOG_SCORE_TANH_SLOPE)).fillna(50.0)


# ═════════════════════════════════════════════════════════════════════════
# DOG SCORE
# ═════════════════════════════════════════════════════════════════════════
def compute_dog_score(df):
    """
    Calcula el Dog Score (0-100) y los indicadores base.
    Añade columnas: atr, rsi, score.
    """
    close = df["close"].astype(float).values
    atr_arr = atr_calc(df, 14)
    rsi_arr = rsi_calc(close, 14).values
    macd_arr = macd_hist(close).values
    _, _, _, width = bollinger_calc(close)
    k, _ = stoch_rsi_calc(close)
    wr = williams_r_calc(df).values

    c1 = to_score(-rsi_arr + 50).values
    c2 = to_score(macd_arr).values
    c3 = to_score(-width.fillna(0).values).values
    c4 = to_score(k.fillna(50).values).values
    c5 = to_score(wr).values

    w = DOG_SCORE_WEIGHTS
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
# FILTRO MULTI-TIMEFRAME
# ═════════════════════════════════════════════════════════════════════════
def compute_htf_indicators(df_htf, ema_period=MTF_TREND_EMA):
    """Dog Score + EMA de tendencia en el HTF."""
    out = compute_dog_score(df_htf)
    out["ema_trend"] = out["close"].astype(float).ewm(
        span=ema_period, adjust=False).mean()
    return out


def mtf_filter_pass(signal_ts, df_ltf, df_htf, mtf_cfg,
                    ema_period=MTF_TREND_EMA,
                    score_threshold=MTF_SCORE_THRESHOLD,
                    direction="SHORT"):
    """
    Aplica el filtro MTF. Devuelve True si la señal pasa.

    Modos:
      · trend:       precio HTF vs EMA(200) → tendencia
      · score:       score HTF vs umbral → sesgo
      · score+trend: ambos
      · none:        no filtra
    """
    mode = (mtf_cfg or {}).get("mode", "none")
    if mode == "none" or df_htf is None or len(df_htf) < 50:
        return True

    htf_idx = df_htf["timestamp"].searchsorted(signal_ts, side="right") - 1
    if htf_idx < 0 or htf_idx >= len(df_htf):
        return False

    row = df_htf.iloc[htf_idx]
    is_short = direction.upper() == "SHORT"

    trend_ok = True
    if "trend" in mode:
        if is_short:
            trend_ok = float(row["close"]) < float(row["ema_trend"])
        else:
            trend_ok = float(row["close"]) > float(row["ema_trend"])

    score_ok = True
    if "score" in mode:
        if is_short:
            score_ok = float(row["score"]) < score_threshold
        else:
            score_ok = float(row["score"]) > score_threshold

    if mode == "trend":
        return trend_ok
    if mode == "score":
        return score_ok
    if mode == "score+trend":
        return trend_ok and score_ok
    return True
