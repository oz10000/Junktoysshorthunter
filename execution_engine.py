#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
execution_engine.py — Simulación de trades y cálculo de niveles
===============================================================
Compartido por scanner_lab_v2.py (backtest) y scanner_engine.py (niveles).

· simulate_short/long: simulación completa (lab).
· compute_signal_levels: solo niveles entry/SL/TP (scanner).
"""
from __future__ import annotations
import numpy as np


# ═════════════════════════════════════════════════════════════════════════
# NIVELES DE SEÑAL (sin simular) — usado por el scanner
# ═════════════════════════════════════════════════════════════════════════
def compute_signal_levels(entry_price, atr_val, asset_cfg, direction="SHORT"):
    """
    Calcula SL y TP para una señal. No simula; solo niveles.
    Respeta tp.type y sl.type del YAML.
    """
    sl_cfg = asset_cfg.get("sl") or {}
    tp_cfg = asset_cfg.get("tp") or {}

    sl_type = sl_cfg.get("type", "atr")
    sl_value = float(sl_cfg.get("value", 2.5))
    tp_type = tp_cfg.get("type", "rr")
    tp_value = float(tp_cfg.get("value", 2.5))

    is_short = direction.upper() == "SHORT"

    if is_short:
        if sl_type == "atr":
            stop = entry_price + sl_value * atr_val
        else:
            stop = entry_price * (1 + sl_value / 100.0)
        if tp_type == "rr":
            risk = stop - entry_price
            target = entry_price - tp_value * risk
        else:
            target = entry_price * (1 - tp_value / 100.0)
    else:
        if sl_type == "atr":
            stop = entry_price - sl_value * atr_val
        else:
            stop = entry_price * (1 - sl_value / 100.0)
        if tp_type == "rr":
            risk = entry_price - stop
            target = entry_price + tp_value * risk
        else:
            target = entry_price * (1 + tp_value / 100.0)

    return {
        "entry_price": float(entry_price),
        "stop_loss": float(stop),
        "take_profit": float(target),
        "atr": float(atr_val),
        "sl_type": sl_type, "sl_value": sl_value,
        "tp_type": tp_type, "tp_value": tp_value,
    }


# ═════════════════════════════════════════════════════════════════════════
# SIMULACIÓN COMPLETA — usado por el laboratorio
# ═════════════════════════════════════════════════════════════════════════
def simulate_short(df, entry_idx, entry_price, atr_val, params):
    """Simula un trade SHORT con TP/SL/PL/Trailing."""
    sl_type = params["sl_type"]; sl_value = params["sl_value"]
    tp_type = params["tp_type"]; tp_value = params["tp_value"]
    pl_enabled = params["pl_enabled"]; pl_trigger = params["pl_trigger"]
    pl_offset = params["pl_offset"]
    trail_enabled = params["trail_enabled"]; trail_mode = params["trail_mode"]
    trail_act = params["trail_activation"]; trail_dist = params["trail_dist_atr"]
    max_bars = params.get("max_bars", 500)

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
            exit_price, exit_reason = stop, "stop"; break
        if low <= target:
            exit_price, exit_reason = target, "target"; break
        if pl_enabled and not pl_active:
            profit_pct = (entry_price - low) / entry_price * 100.0
            if profit_pct >= pl_trigger:
                pl_active = True
                stop = min(stop, entry_price * (1 - pl_offset / 100.0))
        if trail_enabled:
            if not trail_active:
                if trail_mode == "immediate":
                    trail_active = True
                elif trail_mode == "activation":
                    if (entry_price - low) / entry_price * 100.0 >= trail_act:
                        trail_active = True
            if trail_active:
                new_trail = best_price + trail_dist * atr_val
                trail_stop = new_trail if trail_stop is None else min(trail_stop, new_trail)
                if high >= trail_stop:
                    exit_price, exit_reason = trail_stop, "trailing"; break

    if exit_price is None:
        exit_price = float(df["close"].iloc[min(entry_idx + max_bars, len(df) - 1)])
        exit_reason = "max_bars"

    pnl_pct = (entry_price - exit_price) / entry_price * 100.0
    return {"entry_idx": entry_idx, "entry_price": entry_price,
            "exit_price": exit_price, "exit_reason": exit_reason,
            "bars_held": bars_held, "pnl_pct": pnl_pct,
            "entry_date": df["timestamp"].iloc[entry_idx]}


def simulate_long(df, entry_idx, entry_price, atr_val, params):
    """Simula un trade LONG con TP/SL/PL/Trailing."""
    sl_type = params["sl_type"]; sl_value = params["sl_value"]
    tp_type = params["tp_type"]; tp_value = params["tp_value"]
    pl_enabled = params["pl_enabled"]; pl_trigger = params["pl_trigger"]
    pl_offset = params["pl_offset"]
    trail_enabled = params["trail_enabled"]; trail_mode = params["trail_mode"]
    trail_act = params["trail_activation"]; trail_dist = params["trail_dist_atr"]
    max_bars = params.get("max_bars", 500)

    if sl_type == "atr":
        stop = entry_price - sl_value * atr_val
    else:
        stop = entry_price * (1 - sl_value / 100.0)
    if tp_type == "rr":
        risk = entry_price - stop
        target = entry_price + tp_value * risk
    else:
        target = entry_price * (1 + tp_value / 100.0)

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
        if high > best_price:
            best_price = high
        if low <= stop:
            exit_price, exit_reason = stop, "stop"; break
        if high >= target:
            exit_price, exit_reason = target, "target"; break
        if pl_enabled and not pl_active:
            profit_pct = (high - entry_price) / entry_price * 100.0
            if profit_pct >= pl_trigger:
                pl_active = True
                stop = max(stop, entry_price * (1 + pl_offset / 100.0))
        if trail_enabled:
            if not trail_active:
                if trail_mode == "immediate":
                    trail_active = True
                elif trail_mode == "activation":
                    if (high - entry_price) / entry_price * 100.0 >= trail_act:
                        trail_active = True
            if trail_active:
                new_trail = best_price - trail_dist * atr_val
                trail_stop = new_trail if trail_stop is None else max(trail_stop, new_trail)
                if low <= trail_stop:
                    exit_price, exit_reason = trail_stop, "trailing"; break

    if exit_price is None:
        exit_price = float(df["close"].iloc[min(entry_idx + max_bars, len(df) - 1)])
        exit_reason = "max_bars"

    pnl_pct = (exit_price - entry_price) / entry_price * 100.0
    return {"entry_idx": entry_idx, "entry_price": entry_price,
            "exit_price": exit_price, "exit_reason": exit_reason,
            "bars_held": bars_held, "pnl_pct": pnl_pct,
            "entry_date": df["timestamp"].iloc[entry_idx]}
