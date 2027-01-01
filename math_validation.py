#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
math_validation.py — Motor matemático de validación estadística
================================================================
Módulo independiente y reutilizable. Contiene toda la lógica de
validación: PBO, DSR, WFO, WFE, Monte Carlo, Bootstrap, FDR, FWER,
CPCV, Purged CV, MinBTL, estabilidad temporal, correlaciones,
aporte marginal y métricas de cartera.

No depende del repositorio. Solo numpy y pandas.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any, Optional

import numpy as np
import pandas as pd

# ═════════════════════════════════════════════════════════════════════════
# 1. MÉTRICAS BASE
# ═════════════════════════════════════════════════════════════════════════
def compute_metrics(pnls: np.ndarray) -> dict:
    """Métricas base de una lista de PnL porcentuales."""
    pnls = np.asarray(pnls, dtype=float)
    if len(pnls) == 0:
        return {"n": 0, "pf": 0.0, "wr": 0.0, "exp": 0.0, "dd": 0.0,
                "sharpe": 0.0, "sortino": 0.0, "calmar": 0.0}
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    gp = float(wins.sum()) if len(wins) else 0.0
    gl = float(-losses.sum()) if len(losses) else 0.0
    pf = (gp / gl) if gl > 0 else (float("inf") if gp > 0 else 0.0)
    wr = len(wins) / len(pnls) * 100.0
    exp = float(pnls.mean())
    equity = np.cumsum(pnls) / 100.0
    peak = np.maximum.accumulate(equity)
    dd = float((peak - equity).max()) if len(equity) else 0.0
    sharpe = float(pnls.mean() / pnls.std(ddof=1) * math.sqrt(252)) if len(pnls) > 1 and pnls.std(ddof=1) > 0 else 0.0
    downside = pnls[pnls < 0]
    sortino = float(pnls.mean() / downside.std(ddof=1) * math.sqrt(252)) if len(downside) > 1 and downside.std(ddof=1) > 0 else 0.0
    calmar = (exp * 252 / dd) if dd > 0 else 0.0
    return {"n": int(len(pnls)), "pf": pf, "wr": wr, "exp": exp,
            "dd": dd, "sharpe": sharpe, "sortino": sortino, "calmar": calmar}


# ═════════════════════════════════════════════════════════════════════════
# 2. PBO — Probability of Backtest Overfitting (CSCV)
# ═════════════════════════════════════════════════════════════════════════
def pbo_cscv(returns_matrix: np.ndarray, n_splits: int = 16) -> dict:
    """
    CSCV (Combinatorially Symmetric Cross-Validation).
    returns_matrix: (T, N) con T observaciones y N configuraciones.
    Devuelve pbo ∈ [0,1] y logit de la mediana.
    """
    T, N = returns_matrix.shape
    if T < n_splits or N < 2:
        return {"pbo": 1.0, "n_configs": int(N), "n_splits": int(n_splits),
                "reason": "insufficient_data"}
    # Dividir en S bloques de igual tamaño
    block = T // n_splits
    blocks = [returns_matrix[i * block:(i + 1) * block] for i in range(n_splits)]
    from itertools import combinations
    n_comb = 0
    n_over = 0
    for is_idx in combinations(range(n_splits), n_splits // 2):
        oos_idx = [i for i in range(n_splits) if i not in is_idx]
        is_data = np.vstack([blocks[i] for i in is_idx])
        oos_data = np.vstack([blocks[i] for i in oos_idx])
        is_sharpe = is_data.mean(axis=0) / (is_data.std(axis=0, ddof=1) + 1e-12)
        oos_sharpe = oos_data.mean(axis=0) / (oos_data.std(axis=0, ddof=1) + 1e-12)
        best_is = int(np.argmax(is_sharpe))
        rank_oos = int(np.sum(oos_sharpe <= oos_sharpe[best_is]))
        n_comb += 1
        if rank_oos <= N // 2:
            n_over += 1
    pbo = n_over / n_comb if n_comb else 1.0
    return {"pbo": float(pbo), "n_configs": int(N), "n_splits": int(n_splits),
            "n_combinations": int(n_comb)}


# ═════════════════════════════════════════════════════════════════════════
# 3. DSR — Deflated Sharpe Ratio
# ═════════════════════════════════════════════════════════════════════════
def dsr(sharpe: float, n_trials: int, skew: float = 0.0,
        kurt: float = 3.0, T: int = 252) -> float:
    """
    Deflated Sharpe Ratio (Bailey & López de Prado).
    Ajusta el Sharpe por número de pruebas, asimetría y curtosis.
    Devuelve probabilidad ∈ [0,1] de que el Sharpe real > umbral.
    """
    if T < 2 or n_trials < 1:
        return 0.0
    # Umbral de Sharpe esperado bajo H0 con n_trials
    gamma = 0.5772156649  # Euler-Mascheroni
    e_max = ((1 - gamma) * _norm_ppf(1 - 1.0 / n_trials)
             + gamma * _norm_ppf(1 - 1.0 / (n_trials * math.e)))
    sr0 = e_max / math.sqrt(T)
    # Ajuste por skew/kurt
    denom = math.sqrt(1 - skew * sharpe + ((kurt - 1) / 4.0) * sharpe ** 2)
    if denom <= 0:
        return 0.0
    z = (sharpe - sr0) * math.sqrt(T - 1) / denom
    return float(_norm_cdf(z))


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    # Aproximación de Acklam
    if p <= 0 or p >= 1:
        return 0.0
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


# ═════════════════════════════════════════════════════════════════════════
# 4. WFO / WFE — Walk-Forward Optimization y Efficiency
# ═════════════════════════════════════════════════════════════════════════
def wfe(pf_is: float, pf_oos: float) -> float:
    """Walk-Forward Efficiency: PF_OOS / PF_IS."""
    if pf_is <= 0 or not np.isfinite(pf_is):
        return 0.0
    return float(pf_oos / pf_is)


def wfo_folds(pnls_is: np.ndarray, pnls_oos: np.ndarray,
              n_folds: int = 4) -> dict:
    """
    WFO real: divide IS y OOS en folds y compara métricas por fold.
    Devuelve WFE por fold, WFE medio y consistencia.
    """
    n_is = len(pnls_is) // n_folds
    n_oos = len(pnls_oos) // n_folds
    wfes = []
    for i in range(n_folds):
        is_f = pnls_is[i*n_is:(i+1)*n_is]
        oos_f = pnls_oos[i*n_oos:(i+1)*n_oos]
        if len(is_f) < 5 or len(oos_f) < 5:
            continue
        m_is = compute_metrics(is_f)
        m_oos = compute_metrics(oos_f)
        wfes.append(wfe(m_is["pf"], m_oos["pf"]))
    if not wfes:
        return {"wfe_mean": 0.0, "wfe_std": 0.0, "consistency": "UNKNOWN",
                "folds": []}
    mean = float(np.mean(wfes))
    std = float(np.std(wfes))
    if mean >= 0.7 and std <= 0.2:
        cons = "HIGH"
    elif mean >= 0.5:
        cons = "MEDIUM"
    elif mean > 0:
        cons = "LOW"
    else:
        cons = "UNKNOWN"
    return {"wfe_mean": mean, "wfe_std": std, "consistency": cons,
            "folds": [round(w, 4) for w in wfes]}


# ═════════════════════════════════════════════════════════════════════════
# 5. Monte Carlo y Bootstrap
# ═════════════════════════════════════════════════════════════════════════
def monte_carlo_pf(pnls: np.ndarray, n_sims: int = 500,
                   seed: int = 42) -> dict:
    """Remuestreo con reemplazo de la secuencia de trades. Percentil 5 del PF."""
    rng = np.random.default_rng(seed)
    pnls = np.asarray(pnls, dtype=float)
    if len(pnls) < 10:
        return {"pf_p05": 0.0, "pf_median": 0.0, "n_sims": n_sims}
    sims = []
    for _ in range(n_sims):
        sample = rng.choice(pnls, size=len(pnls), replace=True)
        m = compute_metrics(sample)
        sims.append(m["pf"])
    sims = np.array(sims)
    return {"pf_p05": float(np.percentile(sims, 5)),
            "pf_median": float(np.percentile(sims, 50)),
            "n_sims": n_sims}


def bootstrap_expectancy(pnls: np.ndarray, n_sims: int = 1000,
                         seed: int = 42) -> dict:
    """Bootstrap iid de la Expectancy. Percentil 5."""
    rng = np.random.default_rng(seed)
    pnls = np.asarray(pnls, dtype=float)
    if len(pnls) < 10:
        return {"exp_p05": 0.0, "exp_median": 0.0, "n_sims": n_sims}
    sims = []
    for _ in range(n_sims):
        sample = rng.choice(pnls, size=len(pnls), replace=True)
        sims.append(float(sample.mean()))
    sims = np.array(sims)
    return {"exp_p05": float(np.percentile(sims, 5)),
            "exp_median": float(np.percentile(sims, 50)),
            "n_sims": n_sims}


# ═════════════════════════════════════════════════════════════════════════
# 6. FDR / FWER
# ═════════════════════════════════════════════════════════════════════════
def fdr_bh(p_values: list[float], alpha: float = 0.05) -> dict:
    """Benjamini-Hochberg FDR."""
    p = np.asarray(p_values, dtype=float)
    n = len(p)
    if n == 0:
        return {"rejected": [], "q_values": []}
    order = np.argsort(p)
    ranked = p[order]
    q = ranked * n / (np.arange(1, n + 1))
    q = np.minimum.accumulate(q[::-1])[::-1]
    q = np.clip(q, 0, 1)
    rejected = q <= alpha
    return {"rejected": [int(i) for i in order[rejected]],
            "q_values": [float(x) for x in q],
            "alpha": alpha}


def fwer_bonferroni(p_values: list[float], alpha: float = 0.05) -> dict:
    """Bonferroni FWER."""
    p = np.asarray(p_values, dtype=float)
    n = len(p)
    if n == 0:
        return {"rejected": [], "threshold": alpha}
    th = alpha / n
    return {"rejected": [int(i) for i in range(n) if p[i] <= th],
            "threshold": float(th)}


# ═════════════════════════════════════════════════════════════════════════
# 7. CPCV / Purged CV / Embargo
# ═════════════════════════════════════════════════════════════════════════
def purged_split(n: int, n_folds: int = 5, embargo: int = 10) -> list[tuple]:
    """Devuelve (train_idx, test_idx) con purge y embargo."""
    fold_size = n // n_folds
    splits = []
    for i in range(n_folds):
        test_start = i * fold_size
        test_end = test_start + fold_size if i < n_folds - 1 else n
        test_idx = np.arange(test_start, test_end)
        train_idx = np.concatenate([
            np.arange(0, max(0, test_start - embargo)),
            np.arange(min(n, test_end + embargo), n),
        ])
        if len(train_idx) > 0 and len(test_idx) > 0:
            splits.append((train_idx, test_idx))
    return splits


def cpcv(n: int, n_groups: int = 6, n_test_groups: int = 2) -> list[tuple]:
    """Combinatorial Purged Cross-Validation."""
    from itertools import combinations
    groups = np.array_split(np.arange(n), n_groups)
    splits = []
    for test_groups in combinations(range(n_groups), n_test_groups):
        test_idx = np.concatenate([groups[g] for g in test_groups])
        train_idx = np.concatenate([groups[g] for g in range(n_groups) if g not in test_groups])
        splits.append((train_idx, test_idx))
    return splits


# ═════════════════════════════════════════════════════════════════════════
# 8. MinBTL — Minimum Backtest Length
# ═════════════════════════════════════════════════════════════════════════
def min_btl(sharpe: float, max_trials: int = 100) -> float:
    """Mínimo número de años para que un Sharpe sea significativo."""
    if sharpe <= 0:
        return float("inf")
    return float(2.0 * math.log(max_trials) / (sharpe ** 2))


# ═════════════════════════════════════════════════════════════════════════
# 9. Estabilidad temporal
# ═════════════════════════════════════════════════════════════════════════
def temporal_stability(dates: np.ndarray, pnls: np.ndarray,
                       freq: str = "M") -> dict:
    """Métricas por subperíodo (mes/trimestre)."""
    df = pd.DataFrame({"date": pd.to_datetime(dates), "pnl": pnls})
    df["period"] = df["date"].dt.to_period(freq)
    per = df.groupby("period")["pnl"].agg(["mean", "sum", "count"])
    if len(per) == 0:
        return {"periods": 0, "pf_stability": 0.0, "positive_ratio": 0.0}
    positive = (per["sum"] > 0).sum() / len(per)
    return {"periods": int(len(per)),
            "pf_stability": float(per["sum"].std() / (abs(per["sum"].mean()) + 1e-9)),
            "positive_ratio": float(positive),
            "per_period": per.reset_index().to_dict(orient="records")}


# ═════════════════════════════════════════════════════════════════════════
# 10. Correlaciones y aporte marginal
# ═════════════════════════════════════════════════════════════════════════
def correlation_matrix(returns: dict[str, np.ndarray]) -> pd.DataFrame:
    """Matriz de correlación entre activos (series alineadas por longitud mínima)."""
    names = list(returns.keys())
    if len(names) < 2:
        return pd.DataFrame()
    min_len = min(len(v) for v in returns.values())
    mat = np.column_stack([returns[k][:min_len] for k in names])
    return pd.DataFrame(np.corrcoef(mat, rowvar=False), index=names, columns=names)


def leave_one_out(returns: dict[str, np.ndarray]) -> dict:
    """
    Aporte marginal de cada activo al PF global.
    ΔPF_i = PF_all - PF_sin_i.
    """
    names = list(returns.keys())
    if len(names) < 2:
        return {"deltas": {}, "pf_all": 0.0}
    all_pnls = np.concatenate([returns[k] for k in names])
    pf_all = compute_metrics(all_pnls)["pf"]
    deltas = {}
    for k in names:
        others = np.concatenate([returns[j] for j in names if j != k])
        pf_without = compute_metrics(others)["pf"]
        deltas[k] = {"pf_all": pf_all, "pf_without": pf_without,
                     "delta_pf": pf_all - pf_without,
                     "delta_dd": compute_metrics(all_pnls)["dd"] - compute_metrics(others)["dd"]}
    return {"deltas": deltas, "pf_all": pf_all}


# ═════════════════════════════════════════════════════════════════════════
# 11. Métricas de cartera
# ═════════════════════════════════════════════════════════════════════════
def portfolio_metrics(returns: dict[str, np.ndarray],
                      weights: Optional[dict[str, float]] = None) -> dict:
    """Métricas de cartera equiponderada o ponderada."""
    names = list(returns.keys())
    if not names:
        return {"pf": 0.0, "wr": 0.0, "exp": 0.0, "dd": 0.0, "n": 0}
    min_len = min(len(v) for v in returns.values())
    mat = np.column_stack([returns[k][:min_len] for k in names])
    if weights:
        w = np.array([weights.get(k, 1.0 / len(names)) for k in names])
        w = w / w.sum()
        port = mat @ w
    else:
        port = mat.mean(axis=1)
    return compute_metrics(port)


# ═════════════════════════════════════════════════════════════════════════
# 12. Clasificación por capas de evidencia
# ═════════════════════════════════════════════════════════════════════════
def evidence_layers(pbo: float, dsr_val: float, wfe_val: float,
                    mc_p05: float, boot_p05: float,
                    pf_oos: float, n_trades: int) -> dict:
    """
    Clasificación por capas. Devuelve estado y juicios por capa.
    Capa 0: gates duros.
    Capa 1: robustez (PBO, DSR, WFE, MC, Bootstrap).
    Capa 2: rendimiento.
    """
    # Capa 0
    if n_trades < 30:
        return {"state": "RECHAZADO", "reason": "min_trades",
                "layers": {"gate": "fail"}}
    # Capa 1: juicios
    j_pbo = "pos" if pbo <= 0.25 else ("neu" if pbo <= 0.5 else "neg")
    j_dsr = "pos" if dsr_val >= 0.5 else ("neu" if dsr_val > 0 else "neg")
    j_wfe = "pos" if wfe_val >= 0.7 else ("neu" if wfe_val >= 0.5 else "neg")
    j_mc = "pos" if mc_p05 >= 1.0 else ("neu" if mc_p05 >= 0.8 else "neg")
    j_boot = "pos" if boot_p05 >= 0 else ("neu" if boot_p05 > -5 else "neg")
    pos = sum(1 for j in [j_pbo, j_dsr, j_wfe, j_mc, j_boot] if j == "pos")
    neg = sum(1 for j in [j_pbo, j_dsr, j_wfe, j_mc, j_boot] if j == "neg")
    # Capa 2
    j_pf = "pos" if pf_oos >= 1.5 else ("neu" if pf_oos >= 1.2 else "neg")
    if pos >= 4 and j_pf == "pos":
        state = "SOLIDO"
    elif pos >= 2 and j_pf != "neg":
        state = "PROMETEDOR"
    elif neg >= 3:
        state = "RECHAZADO"
    else:
        state = "MARGINAL"
    return {"state": state,
            "layers": {"pbo": j_pbo, "dsr": j_dsr, "wfe": j_wfe,
                       "mc": j_mc, "bootstrap": j_boot, "pf": j_pf},
            "positive": pos, "negative": neg}
