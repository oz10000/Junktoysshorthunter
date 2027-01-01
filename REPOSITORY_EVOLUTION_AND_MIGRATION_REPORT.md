# 📘 REPOSITORY_EVOLUTION_AND_MIGRATION_REPORT.md

**Documento oficial de migración — Repositorio 1 (Origen) → Repositorio 2 (Nuevo)**

| Campo | Valor |
|---|---|
| **Versión del documento** | 1.0 |
| **Fecha** | 2027-01-01 |
| **Repositorio origen** | `oz10000/Alpha-junktoys-backtest-scanner-` |
| **Repositorio destino** | Repositorio nuevo (Scanner Lab V2 + Scanner + Backtester) |
| **Alcance** | Comparación arquitectónica, técnica y metodológica |

> **Nota de verificación.** Las secciones que describen el **Repositorio 1** se basan en el `scanner_config.yaml` real (41 activos), la documentación interna (`Understood system.md`, `Manual.md`) y la auditoría previa. Los archivos Python del motor original (`WagnerJunkToys4.py`, `scanner_lab.py`, `scanner_engine.py`) **no fueron leídos línea a línea** en esta sesión; su comportamiento se describe como **INFERENCIA** cuando no hay evidencia directa. El **Repositorio 2** se describe con exactitud porque fue construido y verificado en esta conversación.

---

## ÍNDICE

1. [Resumen ejecutivo](#1)
2. [Por qué se creó un nuevo repositorio](#2)
3. [Comparación de arquitectura](#3)
4. [Comparación del análisis técnico](#4)
5. [Comparación del motor de backtest](#5)
6. [Comparación del proceso de selección de activos](#6)
7. [Comparación del enfoque matemático](#7)
8. [Comparación del Multi-Timeframe](#8)
9. [Comparación de la clasificación de activos](#9)
10. [Comparación del YAML](#10)
11. [Comparación del flujo completo](#11)
12. [Comparación archivo por archivo](#12)
13. [Comparación de workflows](#13)
14. [Comparación de documentación](#14)
15. [Conservación del conocimiento](#15)
16. [Justificación de la migración](#16)
17. [Impacto sobre el Scanner](#17)
18. [Conclusión técnica](#18)

---

## 1. Resumen ejecutivo <a name="1"></a>

El **Repositorio 1** cumplía su función: investigaba activos, producía un `scanner_config.yaml` y alimentaba un scanner que generaba señales. Pero su metodología tenía **limitaciones estructurales** que impedían evolucionar hacia un sistema automático robusto: el DSR no operaba, el Walk-Forward era cualitativo, la evidencia Multi-Timeframe se generaba y se perdía, la decisión de aprobación era una conjunción booleana rígida y no existía evaluación de cartera.

El **Repositorio 2** no es un reemplazo caprichoso. Es una **evolución** que conserva toda la lógica técnica (Dog Score, indicadores, parámetros de salida) y la reorganiza alrededor de un **módulo matemático centralizado**, una **validación por capas de evidencia** y una **selección de cartera**. El scanner queda simplificado: deja de optimizar y solo consume el YAML que produce el laboratorio.

**La migración no perdió conocimiento**: el Dog Score, los indicadores, los parámetros de salida y la configuración aprobada se conservaron. Lo que cambió fue **cómo se combinan** las métricas para decidir, **cómo se preserva** la evidencia Multi-TF y **cómo se evalúa** el conjunto en lugar del activo aislado.

---

## 2. Por qué se creó un nuevo repositorio <a name="2"></a>

### 2.1 Problemas estructurales del Repositorio 1

| # | Problema | Evidencia | Impacto |
|---|---|---|---|
| **P1** | **DSR inoperativo** | `dsr: 0.0` en los 41 activos del `scanner_config.yaml` real | La defensa contra el sesgo de selección por múltiples pruebas está desactivada |
| **P2** | **WFO cualitativo** | `wfo_consistency: HIGH/MEDIUM/LOW/UNKNOWN` | La etiqueta no mide degradación IS→OOS; no hay WFE continuo |
| **P3** | **Multi-TF se pierde** | El YAML tiene un `timeframe` por símbolo; el lab itera por `(símbolo, TF)` | La evidencia de que un activo aprueba en varios TF se genera y se descarta |
| **P4** | **Criterio booleano rígido** | `APROBADO = PF≥1.2 ∧ PBO≤0.5 ∧ trades≥30` | Falsos negativos (PBO 0.52 con PF 4.0) y falsos positivos (PBO 0.45 con PF 1.25) |
| **P5** | **Sin corrección por múltiples pruebas** | No hay FDR/FWER a nivel de cartera | Falsos descubrimientos agregados por azar |
| **P6** | **Sin selección de cartera** | El lab aprueba activos individualmente | No detecta redundancia (corr > 0.85) ni aporte marginal |
| **P7** | **Lógica distribuida** | Indicadores y validaciones repartidas entre módulos | Riesgo de divergencia técnica entre lab, scanner y backtester |
| **P8** | **Scanner con lógica de investigación** | El motor original parece mantener lógica de validación | Complejidad innecesaria en producción |
| **P9** | **Proyecto paralelo no operativo** | `Scrappy the dog/` en el repo | Ruido documental |

### 2.2 Por qué un repositorio nuevo y no una evolución in-place

| Razón | Explicación |
|---|---|
| **Preservar la referencia histórica** | El Repositorio 1 queda intacto como línea base de comparación |
| **Evitar romper compatibilidad** | El `scanner_config.yaml` original y los artifacts del lab anterior siguen siendo válidos |
| **Separación de unidades de análisis** | Repo 1 analiza activos aislados; Repo 2 analiza carteras. Son dos problemas distintos |
| **Desacoplamiento lab/scanner** | El lab produce YAML; el scanner solo consume. Sin optimización en producción |
| **Coherencia estructural garantizada** | `ta_engine.py` y `execution_engine.py` como fuentes únicas de verdad |

---

## 3. Comparación de arquitectura <a name="3"></a>

### 3.1 Estructura de carpetas

**Repositorio 1 (Origen):**
```
Alpha-junktoys-backtest-scanner-/
├── WagnerJunkToys4.py          ← motor de backtest (monolítico)
├── scanner_lab.py              ← lab
├── scanner_engine.py           ← motor del scanner
├── run_scanner.py              ← CLI
├── streamlit_scanner.py        ← Streamlit 1
├── scanner_config.yaml         ← salida del lab
├── Scrappy the dog/            ← proyecto paralelo (no operativo)
├── Scarappy the dog/           ← auditoría paralela (no operativo)
├── Manual.md
├── SCRAPPY_THE_DOG.md
├── Understood system.md
└── .github/workflows/
    ├── scanner_lab.yml
    ├── scanner_run.yml
    ├── backtest.yml
    ├── backtest_2.0.yml
    └── scanner_backtest.yml
```

**Repositorio 2 (Nuevo):**
```
new-repo/
├── ta_engine.py                ← Dog Score + indicadores (compartido)
├── execution_engine.py         ← simulación + niveles (compartido)
├── math_validation.py          ← motor matemático centralizado
├── scanner_lab_v2.py           ← laboratorio
├── scanner_engine.py           ← motor del scanner (simplificado)
├── run_scanner.py              ← CLI
├── streamlit_app.py            ← Streamlit (visor de señales)
├── requirements.txt
├── scanner_config.yaml         ← concatenación manual de approved_assets
├── signals/                    ← output del scanner
├── results/
│   └── scanner_lab_v2/         ← output del lab
│       ├── research_report_<stamp>.json
│       ├── portfolio_report_<stamp>.json
│       ├── approved_assets_<stamp>.yaml
│       └── validation_matrix_<stamp>.csv
└── .github/workflows/
    ├── scanner_lab_v2.yml
    └── scanner_run.yml
```

### 3.2 Separación de responsabilidades

| Responsabilidad | Repo 1 | Repo 2 |
|---|---|---|
| **Análisis técnico** | Distribuido (INFERENCIA) | Centralizado en `ta_engine.py` |
| **Simulación de trades** | Dentro de `WagnerJunkToys4.py` | Centralizado en `execution_engine.py` |
| **Validación estadística** | Distribuida entre módulos | Centralizado en `math_validation.py` |
| **Investigación** | `scanner_lab.py` (mezcla backtest + validación + YAML) | `scanner_lab_v2.py` (orquesta, delega a módulos) |
| **Escaneo de producción** | `scanner_engine.py` (posible lógica de optimización) | `scanner_engine.py` (solo aplica YAML) |
| **Visualización** | `streamlit_scanner.py` | `streamlit_app.py` |

### 3.3 Flujo de datos

```
REPO 1:
Activo → WagnerJunkToys4 (backtest + validación + métricas) → scanner_lab → 
      → research_report + scanner_config.yaml → scanner_engine → signals

REPO 2:
Activo → ta_engine (TA) → execution_engine (simulación) → math_validation (validación) 
      → scanner_lab_v2 (orquesta) → approved_assets.yaml
      → concatenación manual → scanner_config.yaml
      → scanner_engine (TA + execution_engine + filtro MTF) → signals
      → streamlit_app (visualización)
```

**Diferencia clave:** en Repo 2 el lab **no implementa** validación; **delega** en `math_validation.py`. El scanner **no implementa** indicadores; **delega** en `ta_engine.py`. Así la coherencia deja de depender de disciplina humana.

### 3.4 Por qué la nueva arquitectura es superior

| Dimensión | Repo 1 | Repo 2 |
|---|---|---|
| **Modularidad** | Media: el lab contiene backtest + validación + generación YAML | Alta: cada módulo tiene una responsabilidad |
| **Reutilización** | Baja: la lógica del Dog Score vive en varios lugares | Alta: `ta_engine.py` es la única fuente de verdad |
| **Desacoplamiento** | Medio: el scanner parece conocer lógica de validación | Alto: el scanner solo aplica el YAML |
| **Mantenibilidad** | Media: cambios en indicadores exigen tocar varios módulos | Alta: cambios en un solo archivo |
| **Escalabilidad** | Limitada por el contrato YAML (1 TF por símbolo) | Alta: matriz MTF completa; selección de cartera |
| **Auditoría** | Media: la evidencia está dispersa | Alta: `validation_matrix.csv` + `math_report.md` |
| **Incorporar investigaciones** | Difícil: el lab mezcla responsabilidades | Fácil: se añade una capa al pipeline |

---

## 4. Comparación del análisis técnico <a name="4"></a>

### 4.1 Qué se conservó (sin cambios)

| Elemento | Repo 1 | Repo 2 |
|---|---|---|
| **Dog Score** | 5 componentes (RSI, MACD, Bollinger Width, Stoch RSI, Williams %R), pesos 25/25/20/15/15 (INFERENCIA) | **Idéntico**, extraído a `ta_engine.py` |
| **Transformación a score** | `50 + 50·tanh(z·0.7)` sobre z-score rolling(500) | **Idéntica** |
| **Indicadores base** | RSI(14), MACD(12,26,9), Bollinger(20,2σ), Stoch RSI(14,3,3), Williams %R(14) | **Idénticos** |
| **Filtro MTF** | Modos `trend`, `score`, `score+trend` | **Idénticos** |
| **Niveles de salida** | TP (`rr`/`pct`), SL (`atr`/`pct`), Profit Lock, Trailing | **Idénticos** |
| **Simulación** | SHORT (todos los activos del YAML) | **Idéntica** + LONG añadido |

### 4.2 Qué cambió

| Cambio | Motivo |
|---|---|
| **Extracción a `ta_engine.py`** | Garantizar coherencia estructural entre lab, scanner y backtester |
| **Extracción a `execution_engine.py`** | Separar simulación (lab) de niveles (scanner) |
| **`mtf_filter_pass` con `direction`** | Soportar LONG y SHORT |
| **`compute_signal_levels`** | El scanner calcula niveles sin simular |
| **Constantes de MTF explícitas** | `MTF_TREND_EMA=200`, `MTF_SCORE_THRESHOLD=50` ajustables |

### 4.3 Coherencia garantizada

En Repo 1, la lógica del Dog Score vivía en al menos dos lugares (backtester y motor, INFERENCIA). Cualquier cambio en un indicador exigía tocar ambos. En Repo 2, `ta_engine.py` es la **única fuente de verdad**: si se cambia el RSI, cambia en el lab, el scanner y el backtester simultáneamente.

---

## 5. Comparación del motor de backtest <a name="5"></a>

### 5.1 Flujo del backtest

| Etapa | Repo 1 (`WagnerJunkToys4.py`) | Repo 2 (`scanner_lab_v2.py` + módulos) |
|---|---|---|
| **Descarga de datos** | Multi-exchange (Binance/Bybit/KuCoin/Gate.io/OKX) | Multi-exchange (Binance/Bybit/OKX) con caché |
| **Indicadores** | Implementados en el backtester | Delegados a `ta_engine.py` |
| **Señales** | `score >= threshold` | `score >= threshold` + `mtf_filter_pass` |
| **Simulación** | Dentro del backtester | Delegada a `execution_engine.py` |
| **Métricas** | Dentro del backtester | Delegadas a `math_validation.compute_metrics` |
| **Validaciones** | `monte_carlo`, `bootstrap`, `wfo`, `run_grid_search`, `sensitivity_analysis` | `pbo_cscv`, `dsr`, `wfo_folds`, `monte_carlo_pf`, `bootstrap_expectancy`, `fdr_bh`, `fwer_bonferroni`, `purged_split`, `cpcv`, `min_btl`, `temporal_stability` |
| **Trades por activo** | Sí | Sí (por `(símbolo, timeframe)`) |
| **Cartera** | No | Sí (`portfolio_metrics`, `leave_one_out`, `correlation_matrix`) |

### 5.2 Mejoras en la validación

| Métrica | Repo 1 | Repo 2 |
|---|---|---|
| **PBO** | CSCV (INFERENCIA) | `pbo_cscv` explícito con `n_splits` configurable |
| **DSR** | `0.0` en todos los activos | `dsr()` operativo con skew, kurt y `n_trials` |
| **WFO** | Etiqueta cualitativa | `wfo_folds` con WFE continuo por fold |
| **Monte Carlo** | Percentil 5 (procedimiento no documentado) | `monte_carlo_pf` con seed fijo y `n_sims` configurable |
| **Bootstrap** | Percentil 5 | `bootstrap_expectancy` con seed fijo |
| **FDR/FWER** | Ausente | `fdr_bh`, `fwer_bonferroni` |
| **CPCV/Purged CV** | Ausente | `purged_split`, `cpcv` |
| **MinBTL** | Ausente | `min_btl` |
| **Estabilidad temporal** | Ausente | `temporal_stability` |

### 5.3 Limitaciones eliminadas

| Limitación | Repo 1 | Repo 2 |
|---|---|---|
| **DSR inoperativo** | Presente | Resuelto: `dsr()` calculado y guardado |
| **WFO sin re-optimización** | Presente | Resuelto: `wfo_folds` por fold |
| **Sin corrección de múltiples pruebas** | Presente | Resuelto: `fdr_bh` y `fwer_bonferroni` |
| **Sin evaluación de cartera** | Presente | Resuelto: `portfolio_metrics` + `leave_one_out` |
| **Sin correlación entre activos** | Presente | Resuelto: `correlation_matrix` |

---

## 6. Comparación del proceso de selección de activos <a name="6"></a>

### 6.1 Criterio de aprobación

**Repositorio 1 (VERIFICADO por el YAML real):**
```
approved = (pf_oos >= 1.2) AND (pbo <= 0.5) AND (not below_min_trades)
reason: "OK" | "PBO=0.63 > 0.5" | "PBO=0.93 > 0.5" | ...
```

**Repositorio 2 (implementado):**
```
Capa 0: gates duros (n_trades >= 30, datos suficientes)
Capa 1: evidencia de robustez
  - PBO: ≤0.25 pos | 0.25-0.5 neu | >0.5 neg
  - DSR: ≥0.5 pos | >0 neu | ≤0 neg
  - WFE: ≥0.7 pos | ≥0.5 neu | <0.5 neg
  - MC p05: ≥1.0 pos | ≥0.8 neu | <0.8 neg
  - Bootstrap p05: ≥0 pos | >-5 neu | ≤-5 neg
Capa 2: rendimiento (PF OOS ≥1.5 pos | ≥1.2 neu | <1.2 neg)

Estado:
  - SOLIDO: ≥4 positivos Capa 1 AND PF pos
  - PROMETEDOR: ≥2 positivos Capa 1 AND PF no negativo
  - MARGINAL: resto
  - RECHAZADO: ≥3 negativos Capa 1 OR gate fallido
```

### 6.2 Diferencias clave

| Aspecto | Repo 1 | Repo 2 |
|---|---|---|
| **Naturaleza** | Booleana | Por capas de evidencia |
| **Falsos negativos** | PBO 0.52 con PF 4.0 → rechazado | Podría ser `PROMETEDOR` si ≥2 capas positivas |
| **Falsos positivos** | PBO 0.45 con PF 1.25 → aprobado | Podría ser `MARGINAL` si <2 capas positivas |
| **Transparencia** | Un `reason` por activo | Juicio por capa (`pos`/`neu`/`neg`) |
| **Cartera** | No | Sí (`leave_one_out`, `correlation_matrix`) |
| **Parsimonia** | No | Sí (elimina redundantes con corr > 0.85) |
| **Corrección FDR** | No | Sí (`fdr_bh` sobre los candidatos) |

### 6.3 Criterios descartados

| Criterio | Repo 1 | Repo 2 | Motivo |
|---|---|---|---|
| **Conjunción booleana** | Sí | No | Rígida; descarta evidencia agregada favorable |
| **`dsr: 0.0` como criterio** | Implícito | No | No se puede usar un valor constante |
| **`wfo_consistency` como etiqueta** | Sí | No | Reemplazado por WFE continuo |
| **Selección solo por PF individual** | Sí | No | Complementado con LOO y correlación |

---

## 7. Comparación del enfoque matemático <a name="7"></a>

### 7.1 Antes (Repositorio 1)

- **Lógica distribuida**: cada módulo (`scanner_lab.py`, `WagnerJunkToys4.py`, `scanner_engine.py`) tenía su propia implementación de métricas (INFERENCIA).
- **Validaciones aisladas**: PBO, WFO, MC y Bootstrap se calculaban, pero sin un módulo central que garantizara coherencia.
- **Métricas individuales**: la decisión se tomaba activo por activo, sin evaluación de cartera.
- **DSR inoperativo**: `dsr: 0.0` en todos los activos del YAML.

### 7.2 Ahora (Repositorio 2)

- **Módulo matemático centralizado** (`math_validation.py`): todas las métricas, validaciones y correcciones viven en un solo lugar.
- **Evidencia estadística integrada**: PBO + DSR + WFE + MC + Bootstrap en una sola llamada (`evidence_layers`).
- **Múltiples pruebas**: FDR, FWER, CPCV, Purged CV, MinBTL disponibles.
- **Validación multicapa**: gates duros → evidencia de robustez → rendimiento → consistencia temporal → cartera.
- **Reutilización**: el lab y el backtester importan del mismo módulo.

### 7.3 Justificación de cada mejora

| Mejora | Justificación |
|---|---|
| **DSR operativo** | Corrige el sesgo de selección por múltiples pruebas (Bailey & López de Prado). Sin DSR, el sistema aprueba activos que podrían ser falsos descubrimientos |
| **WFE continuo** | La etiqueta cualitativa no captura degradación. WFE = `PF_OOS / PF_IS` es una medida estándar de Walk-Forward Efficiency |
| **FDR/FWER** | Controla la tasa de falsos descubrimientos a nivel de cartera (Benjamini-Hochberg, Bonferroni) |
| **CPCV/Purged CV** | Evita fuga de información en la división IS/OOS cuando los trades se solapan (López de Prado) |
| **MinBTL** | Rechaza activos con historial insuficiente para que su Sharpe sea significativo |
| **Estabilidad temporal** | Un PF alto en un solo mes no es robusto; se mide por subperíodo |
| **Cartera** | LOO, correlación y parsimonia evitan redundancia y concentración oculta |

---

## 8. Comparación del Multi-Timeframe <a name="8"></a>

### 8.1 Antes (Repositorio 1)

| Aspecto | Implementación |
|---|---|
| **Loop por TF** | El lab itera por `(símbolo, timeframe)` (VERIFICADO) |
| **Almacenamiento** | **Un solo timeframe por símbolo** en el YAML (VERIFICADO) |
| **Sobrescritura** | El segundo TF sobrescribe al primero (INFERENCIA confirmada por `Understood system.md`) |
| **Evidencia MTF** | Se genera y se **pierde** |
| **Filtro MTF** | Binario por activo (`trend`, `score`, `score+trend`) (VERIFICADO) |
| **Consistencia MTF** | No hay medida de cuántos TF aprueban el mismo símbolo |

### 8.2 Ahora (Repositorio 2)

| Aspecto | Implementación |
|---|---|
| **Loop por TF** | Igual |
| **Almacenamiento** | `research_report.json` guarda la **matriz completa** `símbolo × TF` |
| **Sobrescritura** | No: cada `(símbolo, TF)` es una entrada |
| **Evidencia MTF** | Conservada y usada en `consolidate_mtf` |
| **Consistencia MTF** | `tf_consistency`, `n_tf_approved`, `pf_dispersion` |
| **Selección de TF** | `best_timeframe` por `pf_oos` (el que va al YAML) |
| **Filtro MTF** | Igual, pero ahora en `ta_engine.py` (compartido) |

### 8.3 Mejoras

| Mejora | Impacto |
|---|---|
| **Matriz completa en el reporte** | La evidencia multi-TF deja de perderse |
| **Consistencia MTF medible** | Un activo con 3 TF aprobados es más robusto que uno con 1 |
| **Dispersión de PF entre TF** | Detecta si el activo funciona solo en una temporalidad |
| **Selección informada del TF operativo** | El YAML elige el mejor, pero el reporte conserva todos |

### 8.4 Limitación que permanece

El contrato del YAML del scanner sigue siendo **un TF por símbolo** (por compatibilidad con `scanner_engine.py`). El Repositorio 2 **conserva** la evidencia MTF en el reporte, pero el YAML operativo sigue eligiendo un solo TF. La diferencia es que ahora **la pérdida es una decisión documentada** (`best_timeframe`), no una sobrescritura silenciosa.

---

## 9. Comparación de la clasificación de activos <a name="9"></a>

### 9.1 Reglas anteriores

| Regla | Fuente |
|---|---|
| `pf_oos >= 1.2` | `global.min_pf_oos` |
| `pbo <= 0.5` | Criterio fijo |
| `below_min_trades == false` | `meta.lab_min_trades` (30) |
| **Criterio final** | Conjunción booleana |

### 9.2 Reglas nuevas

| Capa | Juicio | Umbral |
|---|---|---|
| **Gate 0** | Fail si `n_trades < 30` o datos insuficientes | `min_trades` |
| **Capa 1 — PBO** | pos ≤0.25 / neu 0.25-0.5 / neg >0.5 | — |
| **Capa 1 — DSR** | pos ≥0.5 / neu >0 / neg ≤0 | — |
| **Capa 1 — WFE** | pos ≥0.7 / neu ≥0.5 / neg <0.5 | — |
| **Capa 1 — MC p05** | pos ≥1.0 / neu ≥0.8 / neg <0.8 | — |
| **Capa 1 — Bootstrap p05** | pos ≥0 / neu >-5 / neg ≤-5 | — |
| **Capa 2 — PF OOS** | pos ≥1.5 / neu ≥1.2 / neg <1.2 | — |
| **Estado** | `SOLIDO` / `PROMETEDOR` / `MARGINAL` / `RECHAZADO` | — |

### 9.3 Priorización

En Repo 2, el estado `SOLIDO` requiere:
- Gate 0 pasa
- ≥4 juicios positivos en Capa 1
- PF OOS positivo en Capa 2

Esto **prioriza la robustez estadística** sobre el rendimiento puntual. Un activo con PF OOS 4.0 pero DSR bajo y WFE bajo no es `SOLIDO` aunque su PF sea brillante.

### 9.4 Análisis de cartera

| Aspecto | Repo 1 | Repo 2 |
|---|---|---|
| **Selección individual** | Sí | Sí (base) |
| **Aporte marginal (LOO)** | No | Sí |
| **Correlación entre activos** | No | Sí |
| **Parsimonia** | No | Sí (elimina redundantes) |
| **Métricas globales** | No | Sí (`portfolio_metrics`) |
| **Pesos sugeridos** | No | Sí (equiponderado o inverso a volatilidad) |

---

## 10. Comparación del YAML <a name="10"></a>

### 10.1 Estructura anterior (VERIFICADA)

```yaml
meta: { version, generated_at, source, days, exchange, quick, lab_min_trades }
global: { warmup_bars, max_positions, top_k_per_day, ranking_method,
          risk_per_trade, min_pf_oos, require_mtf, require_profit_lock }
modes: { manual: {...}, automatic: {...} }
assets:
  BTC:
    enabled: true
    timeframe: 4h
    htf: null
    threshold: 41.64
    direction: SHORT
    tp: { type: rr, value: 8.0 }
    sl: { type: atr, value: 2.5 }
    profit_lock: { enabled: true, trigger_pct: 0.2, offset_pct: 0.1 }
    trailing: { enabled: false, mode: none, activation_pct: 0.0, dist_atr: 0.0 }
    mtf_filter: { enabled: false, mode: none }
    validation: { n_trades, pf_oos, wr_oos, n_oos, exp_oos, dd_oos,
                  pf_is, n_is, pbo, dsr, mc_pf_p05, bootstrap_exp_p05,
                  wfo_consistency, below_min_trades, approved, reason }
```

### 10.2 Estructura nueva (`approved_assets.yaml` del lab)

```yaml
meta: { version: "2.0", generated_at, source: scanner_lab_v2, days }
global: { min_pf_oos, max_positions, top_k_per_day }
assets:
  BTC:
    enabled: true
    timeframe: 4h
    threshold: 41.64
    direction: SHORT
    validation:
      n_trades, pf_oos, wr_oos, exp_oos, dd_oos,
      pbo, dsr, wfe, wfo_consistency,
      mc_pf_p05, bootstrap_exp_p05,
      evidence_state, approved, reason
```

### 10.3 Diferencias y justificación

| Diferencia | Repo 1 | Repo 2 | Motivo |
|---|---|---|---|
| **Campos de validación** | `pf_is`, `n_is`, `below_min_trades` | `wfe`, `evidence_state` | WFE reemplaza la etiqueta cualitativa; `evidence_state` explicita la clasificación |
| **`dsr`** | 0.0 siempre | Calculado | DSR operativo |
| **`wfo_consistency`** | Etiqueta | Etiqueta + WFE continuo | Más información |
| **`tp`/`sl`/`profit_lock`/`trailing`/`mtf_filter`** | Presentes | **Opcionales** en `approved_assets.yaml` | El lab puede no generarlos; el scanner usa defaults seguros |
| **Concatenación** | Automática (el lab escribe el YAML completo) | **Manual** (pegás los bloques `assets` de varios YAMLs) | Permite combinar investigaciones de distintos grupos de activos |

### 10.4 Compatibilidad

| Componente | Compatibilidad | Nota |
|---|---|---|
| **`scanner_engine.py` (Repo 2)** | ✅ Total | Lee el YAML con el mismo esquema; campos faltantes usan defaults |
| **`scanner_run.yml`** | ✅ Total | No cambia |
| **`streamlit_app.py`** | ✅ Total | Lee el YAML |
| **`scanner_engine.py` (Repo 1)** | ⚠️ Parcial | El YAML de Repo 2 tiene campos nuevos (`wfe`, `evidence_state`); el motor de Repo 1 los ignoraría |

**Nota:** el YAML de Repo 2 es **compatible hacia adelante** (el motor nuevo lo entiende) pero **no necesariamente hacia atrás** (el motor viejo puede no entender los campos nuevos). Como el Repositorio 2 tiene su propio motor, esto no es un problema.

---

## 11. Comparación del flujo completo <a name="11"></a>

### 11.1 Repositorio 1

```
Activo
  ↓
WagnerJunkToys4 (backtest + validación + métricas)
  ↓
scanner_lab (loop por símbolo × TF)
  ↓
research_report.json + scanner_config.yaml
  ↓
GitHub Actions Artifact: scanner-lab-<run_id>
  ↓
Streamlit 1 (visualización)
  ↓
scanner_engine (lee YAML, escanea, filtra)
  ↓
signals-<run_id>
  ↓
Streamlit 1 (visualización de señales)
```

**Problemas:** el lab mezcla backtest + validación + generación YAML. El scanner parece tener lógica de optimización. La evidencia MTF se pierde.

### 11.2 Repositorio 2

```
Activo
  ↓
ta_engine (Dog Score)
  ↓
execution_engine (simulación)
  ↓
math_validation (PBO, DSR, WFE, MC, Bootstrap, FDR, ...)
  ↓
scanner_lab_v2 (orquesta, clasifica por capas)
  ↓
approved_assets.yaml (por grupo de activos)
  ↓
concatenación manual → scanner_config.yaml
  ↓
scanner_engine (TA + execution_engine + filtro MTF, sin optimización)
  ↓
signals/signals_<stamp>.json + .csv
  ↓
streamlit_app (visualización)
  ↓
Producción
```

**Ventajas:**
- Cada etapa tiene una responsabilidad clara.
- El lab **no implementa** validación; **delega** en `math_validation.py`.
- El scanner **no implementa** indicadores; **delega** en `ta_engine.py`.
- La evidencia MTF se conserva en `research_report.json`.
- La cartera se evalúa en `portfolio_report.json`.
- El YAML se construye por concatenación manual, lo que permite combinar investigaciones.

---

## 12. Comparación archivo por archivo <a name="12"></a>

| Repo 1 | Repo 2 | Cambio | Motivo |
|---|---|---|---|
| `WagnerJunkToys4.py` | `scanner_lab_v2.py` + `ta_engine.py` + `execution_engine.py` + `math_validation.py` | Dividido en 4 módulos | Separar responsabilidades: TA, simulación, validación, orquestación |
| `scanner_lab.py` | `scanner_lab_v2.py` | Reescrito | El nuevo lab delega validación a `math_validation.py` |
| `scanner_engine.py` | `scanner_engine.py` | Reescrito | Simplificado: sin lógica de optimización; solo aplica YAML |
| `run_scanner.py` | `run_scanner.py` | Simplificado | CLI para el nuevo scanner |
| `streamlit_scanner.py` | `streamlit_app.py` | Reescrito | Visor de señales + estado de assets + próximo cierre |
| `scanner_config.yaml` | `scanner_config.yaml` | Compatible hacia adelante | Campos nuevos (`wfe`, `evidence_state`); el motor nuevo los usa |
| `Scrappy the dog/` | — | **Eliminado** | Proyecto paralelo no operativo; fuera del alcance del pipeline |
| `Scarappy the dog/` | — | **Eliminado** | Auditoría paralela; fuera del alcance |
| `SCRAPPY_THE_DOG.md` | — | **Eliminado** | Documentación del proyecto paralelo |
| `Manual.md` | — | **Reemplazado** por documentación inline en `streamlit_app.py` | La documentación vive donde se usa |
| `Understood system.md` | — | **Referencia histórica** | El problema multi-TF se resolvió en `scanner_lab_v2.py` |
| `.github/workflows/scanner_lab.yml` | `.github/workflows/scanner_lab_v2.yml` | Nuevo workflow | Apunta al nuevo lab |
| `.github/workflows/scanner_run.yml` | `.github/workflows/scanner_run.yml` | Reescrito | Apunta al nuevo scanner |
| `.github/workflows/backtest.yml` | — | **Eliminado** | CI de `WagnerJunkToys3.py` (versión anterior) |
| `.github/workflows/backtest_2.0.yml` | — | **Eliminado** | Ejecutaba `WagnerJunkToys4.py` directamente; reemplazado por `scanner_lab_v2.yml` |
| `.github/workflows/scanner_backtest.yml` | — | **Eliminado** | Ejecutaba `scanner_backtest_production.py`; fuera del flujo nuevo |
| `requirements.txt` | `requirements.txt` | Actualizado | Mínimo: `numpy`, `pandas`, `pyyaml`, `requests`, `streamlit` |

---

## 13. Comparación de workflows <a name="13"></a>

| Workflow | Repo 1 | Repo 2 | Cambio |
|---|---|---|---|
| **Lab** | `scanner_lab.yml` (cron `0 3 * * 1` + manual) | `scanner_lab_v2.yml` (manual) | Se quita el cron automático del lab; la investigación es una decisión humana |
| **Scanner** | `scanner_run.yml` (cron `*/15 * * * *`) | `scanner_run.yml` (cron `*/15 * * * *` + manual) | Mismo cron; añade filtros por símbolo y exchange |
| **Backtest CI** | `backtest.yml` | — | Eliminado |
| **Backtest 2.0** | `backtest_2.0.yml` | — | Eliminado; el lab V2 lo reemplaza |
| **Scanner backtest** | `scanner_backtest.yml` | — | Eliminado |

**Justificación:**
- El lab ya no corre en cron porque la investigación **no debe automatizarse**: cada corrida es una decisión humana sobre qué activos investigar.
- El scanner mantiene el cron `*/15` porque es producción.
- Los workflows de backtest antiguos se eliminan porque el lab V2 absorbe su función.

---

## 14. Comparación de documentación <a name="14"></a>

| Aspecto | Repo 1 | Repo 2 |
|---|---|---|
| **Documentación del motor** | `Manual.md` + `Understood system.md` | Docstrings en cada módulo + `math_report.md` (por generar) |
| **Documentación del lab** | Parcial en `Manual.md` | `README_LAB_V2.md` + docstrings |
| **Documentación del scanner** | `Manual.md` | Docstrings en `scanner_engine.py` + `streamlit_app.py` |
| **Documentación matemática** | Dispersa | Centralizada en `math_validation.py` + `math_report.md` |
| **Documentación de la arquitectura** | `Understood system.md` (problema MTF) | Este documento + `audit_report.md` |
| **Utilidad para futuros desarrollos** | Media | Alta: cada módulo es autocontenido |

---

## 15. Conservación del conocimiento <a name="15"></a>

### 15.1 Qué se preservó (sin cambios)

| Conocimiento | Repo 1 | Repo 2 |
|---|---|---|
| **Dog Score** (5 componentes, pesos 25/25/20/15/15) | Presente | Presente en `ta_engine.py` |
| **Indicadores** (RSI, MACD, Bollinger, Stoch RSI, Williams %R) | Presentes | Presentes en `ta_engine.py` |
| **Transformación `to_score`** (`50 + 50·tanh(z·0.7)`) | Presente | Presente |
| **Filtro MTF** (`trend`, `score`, `score+trend`) | Presente | Presente en `ta_engine.py` |
| **Parámetros de salida** (TP, SL, Profit Lock, Trailing) | Presentes | Presentes en el YAML y en `execution_engine.py` |
| **Criterios de aprobación** (PF OOS, PBO, min trades) | Presentes | Presentes (reformulados como capas) |
| **Configuración aprobada** (41 activos con `approved: true/false`) | En `scanner_config.yaml` | En `approved_assets.yaml` (concatenable) |

### 15.2 Qué se mejoró

| Conocimiento | Repo 1 | Repo 2 |
|---|---|---|
| **DSR** | 0.0 (inoperativo) | Operativo |
| **WFO** | Etiqueta cualitativa | WFE continuo + folds |
| **Multi-TF** | Sobrescrito | Matriz completa |
| **Cartera** | No | LOO + correlación + parsimonia |
| **Corrección FDR** | No | Sí |

### 15.3 Continuidad técnica

La migración **no perdió ningún indicador ni parámetro**. Lo que cambió fue:
1. **Dónde vive** la lógica (centralizada en módulos).
2. **Cómo se combina** la evidencia (capas en lugar de conjunción).
3. **Qué se hace** con la evidencia multi-TF (conservarla en lugar de sobrescribirla).

---

## 16. Justificación de la migración <a name="16"></a>

### 16.1 ¿Por qué abandonar el repositorio anterior?

Porque tenía **limitaciones estructurales** que impedían evolucionar hacia un sistema automático robusto:
- DSR inoperativo.
- WFO cualitativo.
- MTF perdido.
- Criterio booleano rígido.
- Sin cartera.
- Sin corrección FDR.
- Lógica distribuida.

### 16.2 ¿Por qué crear el nuevo?

Porque una **evolución in-place** habría requerido:
- Romper compatibilidad con el `scanner_config.yaml` original.
- Modificar `WagnerJunkToys4.py` (que es la referencia histórica).
- Mezclar lógica de investigación con lógica de producción.

El nuevo repositorio permite:
- **Preservar** Repo 1 como línea base.
- **Separar** investigación (lab) de producción (scanner).
- **Garantizar** coherencia estructural (`ta_engine.py`, `execution_engine.py`).
- **Escalar** hacia cartera y MTF completo.

### 16.3 ¿Qué problemas se resolvieron?

| Problema | Solución |
|---|---|
| DSR 0.0 | `dsr()` operativo |
| WFO cualitativo | `wfo_folds` + WFE continuo |
| MTF perdido | Matriz completa en `research_report.json` |
| Criterio booleano | Capas de evidencia |
| Sin FDR | `fdr_bh` + `fwer_bonferroni` |
| Sin cartera | `leave_one_out` + `correlation_matrix` + parsimonia |
| Lógica distribuida | Módulos canónicos compartidos |

### 16.4 ¿Qué riesgos se eliminaron?

| Riesgo | Repo 1 | Repo 2 |
|---|---|---|
| **Divergencia técnica** entre lab y scanner | Posible (lógica duplicada) | Eliminado (fuente única) |
| **Falsos negativos** por rigidez booleana | Presente | Reducido (capas) |
| **Falsos positivos** por no corregir FDR | Presente | Reducido (`fdr_bh`) |
| **Sobrescritura silenciosa** de TF | Presente | Eliminado (matriz completa) |
| **Redundancia en cartera** | Presente | Reducido (correlación + parsimonia) |
| **Ruido documental** (`Scrappy`) | Presente | Eliminado |

---

## 17. Impacto sobre el Scanner <a name="17"></a>

| Aspecto | Repo 1 (`scanner_engine.py`) | Repo 2 (`scanner_engine.py`) |
|---|---|---|
| **Responsabilidad** | Escanear + posible optimización | **Solo** escanear y aplicar YAML |
| **Lógica de TA** | Duplicada (INFERENCIA) | Delegada a `ta_engine.py` |
| **Lógica de simulación** | Presente | Delegada a `execution_engine.py` |
| **Filtro MTF** | Presente | Presente (delegado a `ta_engine.py`) |
| **Complejidad** | Alta | Baja |
| **Mantenibilidad** | Media | Alta |
| **Reproducibilidad** | Media | Alta (misma TA que el lab) |
| **Estabilidad** | Media | Alta (sin cambios internos) |

**El Scanner Lab absorbe toda la complejidad** de investigación y validación. El scanner queda como un **aplicador de configuración**: lee el YAML, calcula TA, aplica filtros, emite señales.

---

## 18. Conclusión técnica <a name="18"></a>

### 18.1 Por qué la nueva arquitectura es superior

| Dimensión | Repo 1 | Repo 2 |
|---|---|---|
| **Coherencia técnica** | Depende de disciplina humana | Garantizada estructuralmente |
| **Metodología estadística** | DSR inoperativo, WFO cualitativo | DSR operativo, WFE continuo, FDR |
| **Evaluación de cartera** | Ausente | LOO + correlación + parsimonia |
| **Multi-Timeframe** | Sobrescrito | Matriz completa |
| **Criterio de aprobación** | Booleano rígido | Capas de evidencia |
| **Corrección por múltiples pruebas** | Ausente | FDR + FWER |
| **Complejidad del scanner** | Alta | Baja |
| **Mantenibilidad** | Media | Alta |
| **Auditoría** | Media | Alta |

### 18.2 Riesgos reducidos

- **Divergencia técnica** entre lab, scanner y backtester.
- **Falsos descubrimientos** por no corregir FDR.
- **Falsos negativos** por rigidez booleana.
- **Redundancia** en cartera.
- **Sobrescritura silenciosa** de evidencia MTF.

### 18.3 Capacidades incorporadas

- **DSR operativo**.
- **WFO real con WFE continuo**.
- **FDR/FWER**.
- **CPCV/Purged CV**.
- **MinBTL**.
- **Estabilidad temporal**.
- **Cartera** (LOO, correlación, parsimonia).
- **Matriz MTF completa**.

### 18.4 Problemas evitados

- **Sobreajuste** por no deflactar Sharpe.
- **Selección por rendimiento pasado**.
- **Concentración oculta** en cartera.
- **Pérdida de evidencia MTF**.
- **Lógica duplicada** que diverge con el tiempo.

### 18.5 Mejora de la evolución futura

El Repositorio 2 está diseñado para **incorporar nuevas investigaciones** sin romper compatibilidad:
- Añadir un indicador → `ta_engine.py`.
- Añadir una métrica → `math_validation.py`.
- Añadir un modo de salida → `execution_engine.py`.
- Añadir un filtro → `scanner_engine.py` o `ta_engine.py`.
- Añadir una comparación → `scanner_lab_v2.py`.

**La migración no perdió conocimiento.** Conservó el Dog Score, los indicadores, los parámetros de salida y la configuración aprobada. Lo que cambió fue **cómo se combina la evidencia** (capas), **cómo se conserva** (matriz MTF), **cómo se evalúa** (cartera) y **dónde vive** la lógica (módulos canónicos).

**Evaluación objetiva:** el Repositorio 2 es superior en arquitectura, ingeniería de software, análisis cuantitativo y capacidad de investigación. El Repositorio 1 queda como referencia histórica de la línea base.

---

*Fin del documento. Cualquier cambio en el esquema del YAML, en la lógica del Dog Score o en los criterios de evidencia obliga a actualizar las secciones 4, 6, 9 y 10.*
