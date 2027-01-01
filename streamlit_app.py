#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
streamlit_app.py — Visor de señales del Scanner
=================================================
Lee signals/signals_*.json y scanner_config.yaml.
Muestra señales activas, historial, estado de assets, próximos cierres.
"""
import glob
import json
import math
import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Scanner — Signals", layout="wide", page_icon="📡")

SIGNALS_DIR = "signals"
CONFIG_PATH = "scanner_config.yaml"
INTERVALS = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
             "1h": 60, "2h": 120, "4h": 240, "6h": 360, "8h": 480,
             "12h": 720, "1d": 1440}

st.title("📡 Scanner — Signals")

# ═════════════════════════════════════════════════════════════════════════
# Cargar config (para estado de assets y próximo cierre)
# ═════════════════════════════════════════════════════════════════════════
config = {}
try:
    import yaml
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as fh:
            config = yaml.safe_load(fh) or {}
except Exception as exc:
    st.sidebar.warning(f"No se pudo leer {CONFIG_PATH}: {exc}")

assets_cfg = config.get("assets", {}) or {}

# ═════════════════════════════════════════════════════════════════════════
# Sidebar
# ═════════════════════════════════════════════════════════════════════════
st.sidebar.header("Opciones")
if st.sidebar.button("🔄 Refrescar"):
    st.rerun()

symbol_filter = st.sidebar.multiselect(
    "Filtrar símbolos", sorted(assets_cfg.keys()))
show_errors = st.sidebar.checkbox("Mostrar errores", value=False)

# ═════════════════════════════════════════════════════════════════════════
# Cargar señales
# ═════════════════════════════════════════════════════════════════════════
files = sorted(glob.glob(os.path.join(SIGNALS_DIR, "signals_*.json")),
               key=os.path.getmtime, reverse=True)

if not files:
    st.warning("No hay señales todavía. Ejecuta el scanner: "
               "`python run_scanner.py` o lanza el workflow.")
    st.stop()

with open(files[0]) as fh:
    latest = json.load(fh)

# ═════════════════════════════════════════════════════════════════════════
# Métricas top
# ═════════════════════════════════════════════════════════════════════════
st.caption(f"Última ejecución: **{latest.get('generated_at', '?')}** "
           f"· archivo: `{os.path.basename(files[0])}`")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Assets escaneados", latest.get("n_assets_scanned", 0))
c2.metric("Señales activas", latest.get("n_signals", 0))
c3.metric("Errores", latest.get("n_errors", 0))
c4.metric("Archivos históricos", len(files))

# ═════════════════════════════════════════════════════════════════════════
# Señales activas
# ═════════════════════════════════════════════════════════════════════════
st.subheader("📊 Señales activas")

signals = latest.get("signals", []) or []
if not signals:
    st.info("No hay señales activas en esta ejecución.")
else:
    df = pd.DataFrame(signals)
    if symbol_filter:
        df = df[df["symbol"].isin(symbol_filter)]

    # Dedupe: por (symbol, timeframe) quedarse con la última
    if not df.empty:
        df = df.sort_values("bar_timestamp", ascending=False)
        df = df.drop_duplicates(subset=["symbol", "timeframe"], keep="first")
        df = df.sort_values(["symbol", "timeframe"])

        display_cols = ["symbol", "timeframe", "direction", "score", "threshold",
                        "entry_price", "stop_loss", "take_profit", "bar_time_iso"]
        cols = [c for c in display_cols if c in df.columns]
        st.dataframe(df[cols], use_container_width=True)

        # Detalle por señal
        st.subheader("🔍 Detalle")
        for _, row in df.iterrows():
            label = f"{row['symbol']} · {row['timeframe']} · {row['direction']}"
            with st.expander(label):
                cc1, cc2, cc3 = st.columns(3)
                cc1.metric("Score", f"{row['score']:.2f}",
                           delta=f"umbral {row['threshold']:.2f}")
                cc2.metric("Entry", f"{row['entry_price']:.6g}")
                cc3.metric("ATR", f"{row['atr']:.6g}")
                cc1.metric("Stop Loss", f"{row['stop_loss']:.6g}")
                cc2.metric("Take Profit", f"{row['take_profit']:.6g}")
                if row.get("profit_lock"):
                    st.json({"profit_lock": row["profit_lock"],
                             "trailing": row.get("trailing", {})})
                st.caption(f"Bar timestamp: {row['bar_time_iso']}")

# ═════════════════════════════════════════════════════════════════════════
# Errores
# ═════════════════════════════════════════════════════════════════════════
if show_errors and latest.get("errors"):
    st.subheader("⚠️ Errores")
    st.dataframe(pd.DataFrame(latest["errors"]), use_container_width=True)

# ═════════════════════════════════════════════════════════════════════════
# Estado de assets y próximo cierre de vela
# ═════════════════════════════════════════════════════════════════════════
st.subheader("⚙️ Estado de assets y próximo cierre de vela")

if assets_cfg:
    now = datetime.now(timezone.utc)
    rows = []
    for sym, acfg in sorted(assets_cfg.items()):
        if not acfg.get("enabled", False):
            continue
        tf = acfg.get("timeframe", "1h")
        val = acfg.get("validation") or {}

        # Próximo cierre de vela
        minutes = INTERVALS.get(tf, 60)
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        total = (now - epoch).total_seconds() / 60.0
        next_total = math.ceil(total / minutes) * minutes
        next_dt = epoch + timedelta(minutes=next_total)
        mins_to_next = (next_dt - now).total_seconds() / 60.0

        rows.append({
            "Symbol": sym,
            "Timeframe": tf,
            "Threshold": acfg.get("threshold"),
            "Approved": val.get("approved", False),
            "PF_oos": val.get("pf_oos"),
            "PBO": val.get("pbo"),
            "Próximo cierre UTC": next_dt.strftime("%Y-%m-%d %H:%M"),
            "Faltan (min)": round(mins_to_next, 1),
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True)
else:
    st.info("No hay assets en la configuración.")

# ═════════════════════════════════════════════════════════════════════════
# Historial de ejecuciones
# ═════════════════════════════════════════════════════════════════════════
st.subheader("📚 Historial de ejecuciones")
history = []
for f in files[:100]:
    try:
        with open(f) as fh:
            d = json.load(fh)
        history.append({
            "generated_at": d.get("generated_at", "?"),
            "n_assets": d.get("n_assets_scanned", 0),
            "n_signals": d.get("n_signals", 0),
            "n_errors": d.get("n_errors", 0),
            "file": os.path.basename(f),
        })
    except Exception:
        continue
if history:
    st.dataframe(pd.DataFrame(history), use_container_width=True)

# ═════════════════════════════════════════════════════════════════════════
# Descarga
# ═════════════════════════════════════════════════════════════════════════
st.subheader("📥 Descargar")
if files:
    latest_text = json.dumps(latest, indent=2)
    st.download_button(
        "Descargar última señal (JSON)",
        data=latest_text.encode("utf-8"),
        file_name=os.path.basename(files[0]),
        mime="application/json",
    )
