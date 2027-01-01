# Scanner Lab V2: Execution Strategy, Universe Construction, and Migration Validation Report

**Document type:** Architecture & Operations Specification  
**Date:** 2027-01-01  
**Scope:** Optimal execution of Scanner Lab V2, construction of the definitive Scanner Run universe, objective comparison against the previous repository, and a reproducible migration validation protocol.

> **Evidence basis.** The analysis below rests on the verified artifacts of the migration: the Scanner Lab V2 code (`scanner_lab_v2.py`, `ta_engine.py`, `execution_engine.py`, `math_validation.py`), the Scanner Run code (`scanner_engine.py`, `run_scanner.py`, `streamlit_app.py`), the `scanner_config.yaml` of the previous repository (41 assets, `dsr: 0.0` across all entries), and the documented architectural limitations of the previous system. Where a recommendation relies on external methodological literature, the source is cited. Where it relies on the project's own structure, the mechanism is named explicitly.


## Part 1 — How Scanner Lab V2 Should Be Executed

### 1.1 The cost model: why asset × timeframe is the unit of work

Scanner Lab V2's cost is **not linear in assets or timeframes separately**. It is the **product**: every `(symbol, timeframe)` pair requires a separate data download, a separate Dog Score computation over `warmup_bars + rolling window` history, and a separate trade simulation. The search result on multi-symbol backtesting confirms the scale problem: a **1-minute multi-symbol** workload of 300 symbols × 240 bars/day produces **72,000 bars/day (17.5M bars/year)** for the naive approach versus **2,929 bars/day** with position-aware dispatch — a **24.6× reduction** from scheduling alone. Even without that optimization, the implication is structural: **combinations grow multiplicatively, not additively**.

The Lab's own data-fetch layer reinforces this. Each `(symbol, timeframe)` call triggers a cached download with a `DAYS_CAP` per timeframe (1m → 3 days, 4h → 720 days, 1d → 900 days). A 1-minute pair needs only 3 days of data but **~4,300 bars**; a 4-hour pair needs 720 days but only **~4,300 bars**. The bar count is roughly comparable across timeframes for a fixed `BARS_NEEDED = 800`, but the **number of API round-trips** is vastly higher for low timeframes (1-minute data requires many paginated requests). The combinatorial explosion is therefore **driven by low timeframes on many assets**, not by high timeframes.

### 1.2 The 5-hour budget and the real bottleneck

A GitHub Actions job capped at ~5 hours has two hard constraints:

| Constraint | Nature | Implication |
|---|---|---|
| **Wall-clock time** | Hard | Limits total `(symbol, timeframe)` pairs per run |
| **API rate limits** | Soft but frequent | Low timeframes with many assets hit exchange limits before the time limit |

The rate-limit constraint is the **dominant one for 1m–15m timeframes**. A single 1-minute pair can require dozens of paginated requests; 20 assets at 1m can exhaust exchange limits well before 5 hours. The time constraint dominates for **4h–1d timeframes**, where each pair is cheap but the total bar count is capped by `DAYS_CAP`.

### 1.3 Strategy comparison

| Strategy | Pairs per run | Rate-limit risk | Statistical quality | Verdict |
|---|---|---|---|---|
| **Few assets × many timeframes** | Small | Low | **Poor**: few assets → PBO unstable (grid search over few configs); portfolio LOO meaningless with <3 assets | ❌ Not recommended |
| **Many assets × few timeframes** | Medium | **High** at low TF | Good per-TF, but **fragmented**: no cross-TF evidence | ⚠️ Useful for high TF only |
| **All assets × one timeframe** | Large | Moderate | **Good for one TF**: enough assets for PBO and LOO | ✅ **Recommended as the primary axis** |
| **All assets × all timeframes** | **Very large** | **Prohibitive** | Excellent, but **infeasible** in 5h | ❌ Not feasible in one run |
| **Groups by category/volatility/exchange/liquidity** | Medium | Low–moderate | **Good**: grouping reduces per-run cost and adds a **stratification dimension** | ✅ **Recommended as the secondary axis** |
| **Groups by statistical behavior** | Small | Low | Good but **circular**: behavior is what you're trying to measure | ⚠️ Only after a first pass |

**The optimal strategy is a two-dimensional split: all assets (or large groups) × one timeframe per execution, repeated across timeframes.** This maximizes statistical power per run (many assets for PBO/LOO) while keeping the rate-limit and wall-clock cost manageable. Grouping by **exchange or liquidity tier** is a useful secondary axis because it reduces per-run API pressure and produces **stratified evidence** (does an asset approve on Binance but not on Bybit? That's information).

### 1.4 Recommended execution strategy

1. **Primary split: by timeframe.** Run the Lab once per timeframe, covering **all assets** (or a large subset) that are liquid on the chosen exchange. This gives the statistical mass needed for PBO and portfolio LOO within each timeframe.
2. **Secondary split: by asset group** only when the asset count × timeframe cost exceeds the budget. Groups should be **exchange-based** (Binance / Bybit / OKX) because the data source is the natural cost driver, and **liquidity-tier-based** (large-cap / mid-cap / small-cap) because it adds a stratification dimension that the Lab can use in portfolio analysis.
3. **Never split by volatility or statistical behavior in the first pass.** Those are **outcomes** of the analysis, not inputs. Using them as grouping criteria would introduce circularity.
4. **Minimum assets per run: 5–10.** Below that, PBO is computed over too few configurations to be meaningful, and the leave-one-out portfolio contribution is undefined (removing one asset leaves too few to form a portfolio). The `evidence_layers` function requires at least 2 candidates for a portfolio; in practice, 5+ assets are needed for stable estimates.

---

## Part 2 — Execution Planning

### 2.1 The planning matrix

Given the constraint of ~5 hours per GitHub Action, the planning should be expressed as a **matrix of independent runs**, each producing one `approved_assets.yaml`:

| Run | Assets | Timeframes | Estimated pairs | Rate-limit risk | Produces |
|---|---|---|---|---|---|
| **R1** | Top 20 liquid (Binance) | 4h, 1h | 40 | Low | `approved_assets_R1.yaml` |
| **R2** | Top 20 liquid (Binance) | 30m, 15m | 40 | Moderate | `approved_assets_R2.yaml` |
| **R3** | Top 20 liquid (Binance) | 5m, 3m, 1m | 60 | **High** | `approved_assets_R3.yaml` |
| **R4** | Mid-cap 20 (Binance) | 4h, 1h | 40 | Low | `approved_assets_R4.yaml` |
| **R5** | Mid-cap 20 (Binance) | 30m, 15m | 40 | Moderate | `approved_assets_R5.yaml` |
| **R6** | Top 20 (Bybit) | 4h, 1h | 40 | Low | `approved_assets_R6.yaml` |
| **R7** | Top 20 (OKX) | 4h, 1h | 40 | Low | `approved_assets_R7.yaml` |

**Rationale for the split:**

- **High timeframes (4h, 1h) are grouped together** because they are cheap per pair and share similar `DAYS_CAP` (720 and 180 days respectively). They can share a run without risking the rate limit.
- **Low timeframes (1m, 3m, 5m) are grouped together** because they are **expensive and rate-limit-prone**. Grouping them in a dedicated run makes the rate-limit risk **isolated** — if R3 fails, R1/R2/R4–R7 still succeed.
- **Exchange separation** (R6, R7) is a **data-source redundancy check**: an asset that approves on Binance should be compared against the same asset on Bybit. Divergence is **information** about data quality or market microstructure, not a failure.
- **Liquidity-tier separation** (R1–R2 vs R4–R5) adds a **stratification dimension** for portfolio analysis: does the approved set concentrate in large-caps (concentration risk) or span tiers (diversification)?

### 2.2 Time budget per run

The Lab's per-pair cost has three components: **download** (dominated by API round-trips for low TF), **score computation** (dominated by the rolling window over ~800 bars), and **validation** (PBO, DSR, WFO, MC, Bootstrap over the trades). The validation cost is **O(n_sims × n_trades)** per pair and is **independent of timeframe** except through the trade count.

For a 40-pair run at high timeframes (4h/1h), the expected wall-clock is dominated by downloads: each 4h pair needs ~720 days of data (a few hundred bars), each 1h pair needs ~180 days (a few thousand bars). With Binance's 1,000-bar limit, a 1h pair requires ~3–5 requests. Forty pairs → ~200 requests → **well within 5 hours** even with rate limiting.

For a 60-pair run at low timeframes (5m/3m/1m), the download cost **explodes**: a 1m pair with 3 days of data needs ~4,320 bars → ~5 requests; a 3m pair with 7 days needs ~3,360 bars → ~4 requests; a 5m pair with 14 days needs ~4,032 bars → ~5 requests. Sixty pairs → ~280 requests, but the **rate-limit window** (Binance: 1,200 requests/minute weight) makes the **burst pattern** the risk, not the total count. The Lab's `time.sleep(0.08–0.1)` between requests helps, but R3 should be scheduled as a **separate, isolated run** so a rate-limit failure does not compromise the high-timeframe evidence.

### 2.3 The minimum-quality constraint

Statistical quality imposes a **lower bound on assets per run**. The `evidence_layers` function's `SOLIDO` state requires **≥4 positive judgments** in Capa 1 (PBO, DSR, WFE, MC, Bootstrap). With only 3–4 assets, the PBO computation over the configuration grid is **unstable** — the CSCV splits are too few to produce a reliable PBO. With 10+ assets, the PBO is computed over a meaningful number of configurations, and the leave-one-out portfolio contribution has enough peers to be interpretable.

**Therefore: never run the Lab with fewer than 5 assets in a group, and prefer 10–20 per run.** If an exchange only lists 5 liquid assets, run them together and accept the lower statistical power; do not split them further.

---

## Part 3 — Construction of the Definitive Universe

### 3.1 Is simple YAML concatenation correct?

**It is necessary but not sufficient.** The Lab produces `approved_assets.yaml` per run. Each contains an `assets:` block with the approved symbols. **Simple concatenation** (copying the `assets:` blocks one after another) produces a valid YAML **if and only if the symbol keys are unique across runs**. If the same symbol appears in two runs (e.g., BTC approved in R1 at 4h and in R2 at 30m), **naive concatenation either errors (duplicate keys) or silently keeps the last one** — exactly the multi-timeframe overwrite problem that the migration was designed to solve.

The GitLab CI documentation confirms the correct semantics for composition: **deep merge** where hash maps are merged at any depth, and **when a key exists in both, the last included file takes precedence** for scalar values. Applied to YAML composition:

- **Assets with different symbols** → merge is safe (union of keys).
- **Assets with the same symbol** → **scalar fields** (`timeframe`, `threshold`, `direction`) would **overwrite**, losing the multi-timeframe evidence.
- **Nested maps** (`validation`, `tp`, `sl`) would merge, mixing evidence from different timeframes — semantically wrong.

**Therefore: concatenation is correct only for symbols that appear in exactly one run.** For symbols that appear in multiple runs (multiple timeframes), a **merge policy** is required.

### 3.2 The merge policy

The recommended policy has three rules:

1. **Deduplicate by symbol, keeping the best timeframe.** If a symbol is approved in multiple timeframes, the `approved_assets.yaml` keeps **one** entry per symbol — the timeframe with the **highest `pf_oos`** (the same criterion the Lab uses in `select_best_timeframe`). This preserves compatibility with `scanner_engine.py` (which reads a single `timeframe` string per symbol) and avoids the overwrite problem.
2. **Preserve the full evidence in a separate master file.** The multi-timeframe evidence (all timeframes evaluated, all metrics, all decisions) lives in **`research_report.json`** and **`validation_matrix.csv`**, not in the operational YAML. The operational YAML is a **projection** of the master evidence, not the evidence itself.
3. **Resolve conflicts by evidence, not by order.** If two runs produce the same symbol with different `pf_oos`, the higher `pf_oos` wins. If `pf_oos` is tied (within a tolerance), the **lower `pbo`** wins; if still tied, the **higher `wfe`** wins. The tie-breaking order is **deterministic and documented**, so the merge is reproducible.

### 3.3 The validation step after merge

A post-merge validation should check:

| Check | What it catches |
|---|---|
| **Duplicate symbol keys** | Concatenation errors |
| **Schema completeness** | Missing `enabled`, `timeframe`, `threshold`, `validation` |
| **`approved` consistency** | `enabled: true` with `approved: false` (the scanner would silently skip) |
| **Timeframe validity** | `timeframe` not in `{1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 1d}` |
| **Threshold range** | `threshold` outside [0, 100] |
| **Validation field presence** | `pf_oos`, `pbo`, `dsr` present for traceability |

A small `merge_yaml.py` script (not part of the Lab, part of the **operator toolkit**) should perform these checks and **refuse to write** a merged file that fails any of them.

### 3.4 The definitive universe

The **definitive universe** is the merged `scanner_config.yaml` that results from:

1. All `approved_assets.yaml` files from all runs.
2. Deduplication by symbol (best timeframe per rule 3.2).
3. Post-merge validation (rule 3.3).
4. **Optional portfolio pruning**: run `leave_one_out` and `correlation_matrix` over the **merged** set to detect symbols that are redundant at the portfolio level (correlation > 0.85 with a higher-PF symbol). This is a **second filter** after the individual approval — the Lab's `portfolio_report` evaluates the portfolio **within a run**, but the merged universe needs its own portfolio evaluation.

**Key distinction:** the Lab's `portfolio_report` is **per-run**. The merged universe's portfolio analysis is a **cross-run** analysis that must be performed by the operator after merge. It is the same `math_validation` functions (`leave_one_out`, `correlation_matrix`, `portfolio_metrics`) applied to the merged asset set — the module is reusable, the scope is different.

---

## Part 4 — Construction of the Master Knowledge Base

### 4.1 The three-layer model

The accumulated knowledge from all Lab runs should live in **three layers**, each with a distinct role:

| Layer | Artifact | Purpose | Update frequency |
|---|---|---|---|
| **Layer 1 — Run evidence** | `research_report_<stamp>.json`, `validation_matrix_<stamp>.csv` per run | Full evidence of what the Lab computed: every `(symbol, timeframe)` pair, every metric, every judgment | Every run |
| **Layer 2 — Master evidence** | `master_evidence.csv` (append-only) | A **single table** consolidating all run evidence: one row per `(symbol, timeframe, run_stamp)`. Append-only, never overwritten | After each run (append) |
| **Layer 3 — Operational config** | `scanner_config.yaml` (merged, validated) | The **current** operational universe. Regenerated from Layer 2 using the merge policy | When the universe is updated |

### 4.2 Why this layering

- **Layer 1 preserves raw evidence.** If a bug is found in `math_validation.py` six months later, the raw evidence can be **re-processed** without re-running the Lab. This is the reproducibility guarantee.
- **Layer 2 enables cross-run analysis.** It is the **only** file that supports questions like "did BTC's `pf_oos` improve or degrade across runs?" or "is the approved set becoming more concentrated over time?". It is **append-only**, so the history is never lost.
- **Layer 3 is the operational contract.** It is **derived** from Layer 2; it can be **regenerated** at any time by applying the merge policy. It is not evidence; it is a **decision** about the current universe.

### 4.3 Master file design

The `master_evidence.csv` should have these columns (one row per `(symbol, timeframe, run_stamp)`):

| Column | Type | Source |
|---|---|---|
| `run_stamp` | string (ISO) | Lab run timestamp |
| `symbol` | string | `research_report` |
| `timeframe` | string | `research_report` |
| `n_trades_full`, `n_trades_oos` | int | `research_report` |
| `pf_oos`, `wr_oos`, `exp_oos`, `dd_oos` | float | `research_report` |
| `pbo`, `dsr`, `wfe` | float | `research_report` |
| `wfo_consistency` | string | `research_report` |
| `mc_pf_p05`, `bootstrap_exp_p05` | float | `research_report` |
| `evidence_state` | string | `research_report` |
| `approved` | bool | `research_report` |
| `config_hash` | string | Hash of the run's config (for reproducibility) |

**Append policy:** each run appends its rows. If a `(symbol, timeframe)` pair is re-run with the same `config_hash`, the **new row supersedes** the old one for **operational** purposes but **both rows remain** in the master file for historical analysis. The operational projection (Layer 3) uses the **latest** row per `(symbol, timeframe)`.

### 4.4 Why not a single "master JSON"?

A single master JSON would be **easy to corrupt** (one write error loses everything), **hard to query** (nested structure), and **hard to append** (full rewrite required). The **CSV append-only** design is the standard pattern for time-series evidence: it is **append-friendly**, **query-friendly** (pandas `read_csv` with `concat`), and **recoverable** (if the last append is corrupt, drop the last row). The trade-off is that the CSV does not preserve the **nested** `evidence_layers` judgments — those live in Layer 1's JSON. The CSV is the **flat projection** for analysis; the JSON is the **full record** for audit.

---

## Part 5 — Comparison: Previous Repository vs New Repository

### 5.1 Architecture

| Dimension | Previous repo | New repo |
|---|---|---|
| **Unit of analysis** | Individual asset | **Asset × timeframe** evidence + **portfolio** |
| **Separation of concerns** | Lab contains backtest + validation + YAML generation | Lab **orchestrates**; `ta_engine`, `execution_engine`, `math_validation` **implement** |
| **Coherence mechanism** | Human discipline (lógica duplicada, INFERENCIA) | **Structural** (`ta_engine.py` shared by lab and scanner) |
| **Scanner complexity** | Appears to include optimization logic (INFERENCIA) | **Only** applies the YAML; no optimization |
| **Multi-timeframe storage** | One `timeframe` per symbol in YAML; overwrite | **Full matrix** in `research_report.json`; one operational TF in YAML |
| **Portfolio analysis** | Absent | `leave_one_out`, `correlation_matrix`, `portfolio_metrics` |

### 5.2 Technical analysis

| Component | Previous repo | New repo | Change |
|---|---|---|---|
| **Dog Score** | 5 components, weights 25/25/20/15/15 (INFERENCIA) | **Identical**, in `ta_engine.py` | Preserved |
| **Indicators** | RSI(14), MACD(12,26,9), Bollinger(20,2σ), Stoch RSI(14,3,3), Williams %R(14) (INFERENCIA) | **Identical** | Preserved |
| **`to_score` transform** | `50 + 50·tanh(z·0.7)` (INFERENCIA) | **Identical** | Preserved |
| **MTF filter** | `trend`, `score`, `score+trend` (VERIFIED) | **Identical**, plus `direction` support | Extended |
| **Signal levels** | Inside backtester | `execution_engine.compute_signal_levels` | Extracted for reuse |

### 5.3 Backtesting and validation

| Aspect | Previous repo | New repo | Verdict |
|---|---|---|---|
| **PBO** | CSCV (INFERENCIA) | `pbo_cscv` with configurable `n_splits` | **Improved**: explicit, configurable |
| **DSR** | `0.0` across all 41 assets (VERIFIED) | `dsr()` with skew, kurt, `n_trials` | **Fixed**: now operational |
| **WFO** | Qualitative label (`wfo_consistency`) | `wfo_folds` with **WFE per fold** | **Improved**: continuous degradation measure |
| **Monte Carlo** | `mc_pf_p05` (procedure undocumented) | `monte_carlo_pf` with seed, `n_sims` | **Improved**: reproducible |
| **Bootstrap** | `bootstrap_exp_p05` | `bootstrap_expectancy` with seed | **Improved**: reproducible |
| **FDR/FWER** | Absent | `fdr_bh`, `fwer_bonferroni` | **Added**: multiple-testing correction |
| **CPCV/Purged CV** | Absent | `purged_split`, `cpcv` | **Added**: leakage-safe validation |
| **MinBTL** | Absent | `min_btl` | **Added**: minimum history check |
| **Temporal stability** | Absent | `temporal_stability` | **Added**: sub-period consistency |
| **Portfolio** | Absent | `leave_one_out`, `correlation_matrix`, `portfolio_metrics` | **Added**: portfolio-level evidence |

The literature supports these additions: **CPCV** produces C(N, K) folds tiling into multiple out-of-sample paths and is documented as outperforming traditional methods with **lower PBO and superior DSR**. Walk-Forward, by contrast, exhibits **notable shortcomings in false discovery prevention** with increased temporal variability— which is precisely why the migration replaces the qualitative WFO label with a **continuous WFE** and adds **CPCV** as a separate, stronger validation. A rigorous IS/WFA/OOS protocol with **rolling windows and purge gaps** is the documented standard for mitigating overfitting in quantitative strategies, and the new repo implements exactly that structure.

### 5.4 Asset classification

| Aspect | Previous repo | New repo |
|---|---|---|
| **Decision rule** | Boolean conjunction (`pf_oos ≥ 1.2` ∧ `pbo ≤ 0.5` ∧ `not below_min_trades`) | **Layered evidence**: Gate 0 → Capa 1 (PBO, DSR, WFE, MC, Bootstrap) → Capa 2 (PF OOS) |
| **States** | `approved` / `not approved` | `SOLIDO` / `PROMETEDOR` / `MARGINAL` / `RECHAZADO` |
| **Reason** | Free-text string (`"PBO=0.63 > 0.5"`) | Structured judgment per layer (`pos`/`neu`/`neg`) |
| **Falsos negativos** | PBO 0.52 with PF 4.0 → rejected | Could be `PROMETEDOR` if ≥2 layers positive |
| **Falsos positivos** | PBO 0.45 with PF 1.25 → approved | Could be `MARGINAL` if <2 layers positive |

**Evidence from the previous YAML:** ETH (`pf_oos: 5.0`, `pbo: 0.627`) was rejected; XLM (`pf_oos: 6.065`, `pbo: 0.984`) was rejected; TRX (`pf_oos: 3.478`, `pbo: 0.933`) was rejected. The previous system's **most defensible** behavior was rejecting high-PF assets with high PBO. The new system **preserves** that defensibility (PBO is still a Capa 1 judgment) but **adds** the ability to distinguish a **marginal rejection** (PBO 0.52 with everything else positive) from a **clear rejection** (PBO 0.98). That distinction is the core methodological improvement.

### 5.5 YAML and workflows

| Aspect | Previous repo | New repo |
|---|---|---|
| **YAML schema** | `meta`, `global`, `modes`, `assets` with `tp`/`sl`/`profit_lock`/`trailing`/`mtf_filter`/`validation` | Same `meta`/`global`/`assets` structure; `validation` adds `wfe`, `evidence_state`; `tp`/`sl`/etc. **optional** (scanner defaults if absent) |
| **Concatenation** | Automatic (lab writes full YAML) | **Manual** (operator concatenates `approved_assets` blocks) |
| **Compatibility** | — | **Forward-compatible**: new scanner reads old schema; old scanner would ignore new fields |
| **Lab workflow** | Cron `0 3 * * 1` + manual | **Manual only** (research is a human decision) |
| **Scanner workflow** | Cron `*/15 * * * *` | Same cron + manual filters |

### 5.6 Streamlit

| Aspect | Previous repo | New repo |
|---|---|---|
| **Purpose** | Visualize scanner signals | **Signals + asset state + next candle close + history** |
| **Data source** | `signals` artifact | `signals/signals_*.json` + `scanner_config.yaml` |
| **Next evaluation** | Absent | **Present**: minutes to next candle close per timeframe |
| **Download** | Not explicit | **Download latest signal JSON** |

---

## Part 6 — Consequences of the Migration

### 6.1 Advantages

| Advantage | Mechanism |
|---|---|
| **Structural coherence** | `ta_engine.py` shared by lab and scanner → **impossible** for TA to diverge without touching both |
| **Operational DSR** | `dsr()` computes a real Deflated Sharpe; the previous `0.0` was dead weight |
| **Continuous WFE** | WFO degradation is a **number** (`PF_OOS/PF_IS` per fold), not a label |
| **Multiple-testing correction** | `fdr_bh` and `fwer_bonferroni` control false discoveries at the portfolio level |
| **Portfolio evidence** | `leave_one_out` and `correlation_matrix` detect redundancy and measure marginal contribution |
| **MTF preservation** | `research_report.json` keeps the **full matrix**; only the operational YAML projects one TF |
| **Simplified scanner** | `scanner_engine.py` **only** applies the YAML; no optimization logic |
| **Reproducibility** | Seeds on MC/Bootstrap; `config_hash` in the master evidence; append-only history |

### 6.2 Disadvantages and new risks

| Disadvantage / risk | Nature | Mitigation |
|---|---|---|
| **Manual YAML concatenation** | Operator error (duplicate keys, schema drift) | `merge_yaml.py` validation (Part 3.3) |
| **Manual Lab execution** | Research may become stale if not run regularly | Scheduled review cadence (e.g., monthly) |
| **Two-repo operational overhead** | Operator must manage two repositories | Documented handoff (Part 9); the scanner only needs `scanner_config.yaml` |
| **Cross-run portfolio analysis is manual** | The Lab's portfolio report is per-run | Operator runs `leave_one_out` on the merged set (Part 3.4) |
| **`approved_assets.yaml` may lack `tp`/`sl`** | Scanner uses defaults if absent | Operator should verify defaults match the intended strategy, or enrich the YAML |

### 6.3 What risks disappeared

| Risk | Previous repo | New repo |
|---|---|---|
| **DSR 0.0** | Present (VERIFIED across 41 assets) | **Eliminated**: DSR computed |
| **Qualitative WFO** | Present | **Eliminated**: WFE continuous |
| **MTF overwrite** | Present | **Eliminated** in evidence; **projected** to one TF in YAML by design |
| **Boolean rigidity** | Present | **Reduced**: layered evidence |
| **No FDR** | Present | **Eliminated**: `fdr_bh` available |
| **No portfolio analysis** | Present | **Eliminated**: LOO + correlation |
| **TA divergence** | Possible (duplicated logic) | **Eliminated structurally** |

### 6.4 What changed in maintenance, evolution, research, reproducibility, audit, signals

| Dimension | Change | Direction |
|---|---|---|
| **Maintenance** | TA changes in **one** file (`ta_engine.py`) instead of multiple | **Simpler** |
| **Evolution** | New indicator = add to `ta_engine.py`; new metric = add to `math_validation.py` | **Easier** |
| **Research** | Lab can now test **layered evidence** and **portfolio** hypotheses | **Richer** |
| **Reproducibility** | Seeds + `config_hash` + append-only master | **Stronger** |
| **Audit** | `validation_matrix.csv` + `math_report.md` + `evidence_layers` judgments | **More transparent** |
| **Signal generation** | Scanner is a **pure function** of the YAML | **More predictable** |

---

## Part 7 — Methodology to Compare the Signals of Both Scanners

### 7.1 What not to do

**Do not compare only Profit Factor and Win Rate.** These are **point estimates** that ignore stability, robustness, drawdown, expectancy, frequency, quality, persistence, OOS behavior, sensitivity, cross-timeframe consistency, and portfolio behavior. Two scanners can have identical PF and WR and **radically different risk profiles**.

### 7.2 The comparison framework: 7 dimensions

| Dimension | Metric | How to compute | Why it matters |
|---|---|---|---|
| **1. Profitability** | PF, Expectancy, Profit per trade | Per-scanner over the **same out-of-sample window** | The baseline comparison |
| **2. Risk** | Max Drawdown, Calmar, Recovery Factor | Equity curve of **all signals** (not per-asset average) | Two scanners with same PF can have different DD |
| **3. Stability** | Temporal stability (per month/quarter), positive-period ratio | `temporal_stability` from `math_validation` | A high PF concentrated in one month is fragile |
| **4. Robustness** | PBO, DSR, WFE of the **signal set** | `pbo_cscv` over the signal returns; `dsr` with `n_trials` = number of configs tested | Deflates selection bias |
| **5. Frequency and quality** | Signals/day, signals per asset, hit rate per timeframe | Count + per-asset breakdown | A scanner that emits 100 signals/day with PF 1.1 is **not** better than one with 5 signals/day and PF 2.0 |
| **6. Cross-timeframe consistency** | TF consistency of signals: does the same asset signal in multiple TFs? | For each asset, count TFs with a signal; measure `pf_dispersion` across TFs | A signal that appears in 4 TFs is stronger evidence |
| **7. Portfolio behavior** | Portfolio PF, DD, Sharpe; LOO contribution; correlation matrix | `portfolio_metrics` over the signal PnL series; `leave_one_out` | The **system-level** comparison |

### 7.3 The comparison protocol

1. **Align the windows.** Both scanners must be evaluated on the **same out-of-sample period** (e.g., the last 90 days not used by either lab). If the windows differ, the comparison is invalid.
2. **Align the universe.** Compare on the **same asset set** (the intersection of both scanners' approved universes) **and** on each scanner's **own universe**. The first comparison isolates **signal quality**; the second measures **universe selection quality**.
3. **Run both scanners on the same data.** Use the **same data source** (e.g., Binance) for both. If one scanner uses a different exchange, the comparison confounds **signal quality** with **data source**.
4. **Compute the 7 dimensions** for each scanner.
5. **Statistical test on the difference.** For PF and Expectancy, use a **paired bootstrap** over the signal PnL series (resample signals with replacement, compute the difference, report the 5–95% interval). A difference whose interval **includes zero** is **not** evidence of superiority.
6. **Pre-register the decision rule.** Before looking at the results, state: "Scanner A is superior if (a) its PF is higher with a bootstrap interval excluding zero, **and** (b) its Max DD is not worse by more than X%, **and** (c) its DSR is higher." Pre-registration prevents **post-hoc rationalization** of whichever scanner looks better.

### 7.4 The decisive comparison: OOS signal PnL

The **only** comparison that matters is the **out-of-sample PnL of the signals** each scanner would have emitted. This requires:

- **Historical signals**: run each scanner **as of** each historical date (or replay the scanner logic over history), collect the signals, and simulate their PnL with the **same execution engine**.
- **Same execution**: both scanners' signals must be simulated with the **same** TP/SL/PL/Trailing logic. If the scanners embed different execution logic, the comparison conflates **signal quality** with **execution quality**.
- **Portfolio aggregation**: the signals from all approved assets form a portfolio; the portfolio PnL is what matters, not the per-asset average.

**A scanner that emits a signal for one asset is not "better" than one that emits for ten** if the ten are correlated. The portfolio comparison resolves this.

---

## Part 8 — Migration Validation Protocol

### 8.1 The validation checklist

| # | Check | Method | Pass criterion |
|---|---|---|---|
| **V1** | **TA coherence** | Run `ta_engine.compute_dog_score` on a fixed OHLCV sample; compare to the previous repo's Dog Score on the same sample | Correlation > 0.99; max abs diff < 1e-6 |
| **V2** | **Execution coherence** | Run `execution_engine.simulate_short` on a fixed signal series; compare to the previous repo's simulation | Identical trade list (entry, exit, PnL) for the same inputs |
| **V3** | **MTF filter coherence** | Run `mtf_filter_pass` on a fixed LTF/HTF pair; compare to the previous repo's filter | Same pass/fail decision for the same inputs |
| **V4** | **Schema compatibility** | Load a previous `scanner_config.yaml` into the new `scanner_engine.py` | No errors; all `approved: true` assets scanned |
| **V5** | **Evidence layer sensitivity** | Re-classify the previous 41 assets using `evidence_layers` | The new states are **consistent** with the previous `approved` (no asset approved in old but `RECHAZADO` in new unless the new evidence justifies it) |
| **V6** | **DSR operational** | Check `dsr` values in the new `research_report.json` | Non-zero, non-constant across assets |
| **V7** | **WFE continuous** | Check `wfe` values in the new `research_report.json` | Non-constant; correlates with `wfo_consistency` label |
| **V8** | **Portfolio LOO** | Run `leave_one_out` on the merged universe | At least one asset with **negative** ΔPF (the analysis is discriminative) |
| **V9** | **Correlation matrix** | Run `correlation_matrix` on the merged universe | Matrix computed; **at least one pair** with correlation > 0.85 (otherwise the analysis is under-powered) |
| **V10** | **Signal replay** | Replay both scanners over the same OOS window; compare signal sets | Signal dates/times aligned; differences explained by documented changes |

### 8.2 How to interpret the results

- **V1–V3 fail** → the TA or execution logic **diverged**. Do not proceed; fix the divergence.
- **V4 fails** → the schema is **not compatible**. Fix the schema before migrating the universe.
- **V5 shows an asset approved in old but `RECHAZADO` in new** → the new evidence (DSR, WFE, MC) is **stricter**. This is **expected** if the old system was approving with `dsr: 0.0`; document it as **intentional**.
- **V6 shows `dsr` constant** → the DSR is **still not computing**; investigate `dsr()` inputs (skew, kurt, `n_trials`).
- **V8 shows all ΔPF positive** → the LOO is **not discriminative** (either the universe is too small or the assets are too correlated). Expand the universe or accept that the LOO is not informative for this set.
- **V9 shows no correlation > 0.85** → the universe is **already diverse**; the parsimony step has nothing to remove. This is **good news**, not a failure.

### 8.3 The migration is validated when

1. **V1–V4 pass** (coherence and compatibility).
2. **V6 and V7 pass** (DSR and WFE are operational).
3. **V10 passes** (signal replay shows **documented** differences, not **unexplained** differences).

**V5, V8, V9 are informative but not pass/fail** — they describe the **behavior** of the new system, not its **correctness**.

---

## Part 9 — Recommended Execution Strategy

### 9.1 The operational procedure

| Step | Action | Output | Validation |
|---|---|---|---|
| **1** | Run Lab V2 on **Top 20 liquid, 4h + 1h** | `approved_assets_R1.yaml` | Schema check |
| **2** | Run Lab V2 on **Top 20 liquid, 30m + 15m** | `approved_assets_R2.yaml` | Schema check |
| **3** | Run Lab V2 on **Top 20 liquid, 5m + 3m + 1m** (isolated, rate-limit risk) | `approved_assets_R3.yaml` | Schema check; verify no rate-limit failures |
| **4** | Run Lab V2 on **Mid-cap 20, 4h + 1h** | `approved_assets_R4.yaml` | Schema check |
| **5** | Run Lab V2 on **Bybit Top 20, 4h + 1h** | `approved_assets_R6.yaml` | Schema check; compare to R1 |
| **6** | **Append** all run evidence to `master_evidence.csv` | `master_evidence.csv` | Row count; `config_hash` present |
| **7** | **Merge** all `approved_assets_*.yaml` using the merge policy (Part 3.2) | `scanner_config.yaml` | Post-merge validation (Part 3.3) |
| **8** | **Cross-run portfolio analysis**: `leave_one_out`, `correlation_matrix` on the merged universe | `portfolio_master_report.json` | At least one redundant pair or one negative ΔPF |
| **9** | **Prune** redundant assets (correlation > 0.85, lower PF) | Final `scanner_config.yaml` | Asset count; schema check |
| **10** | **Run Scanner** on the final config | `signals/signals_<stamp>.json` | Signal count; no errors |
| **11** | **Compare** signals with the previous scanner (Part 7) | `comparison_report.md` | 7-dimension table; bootstrap intervals |
| **12** | **Document** results | Update `REPOSITORY_EVOLUTION_AND_MIGRATION_REPORT.md` | — |

### 9.2 Is there a better procedure?

**Yes, one refinement:** **run the portfolio analysis (step 8) BEFORE the final merge (step 7)** on the **union** of all `approved_assets` (not the deduplicated set). This lets the portfolio analysis inform **which timeframe to keep** when a symbol appears in multiple runs. If BTC is approved at 4h and 30m, and BTC-30m is **redundant** with ETH-30m (corr > 0.85) while BTC-4h is **not** redundant with anything, the merge policy should **prefer 4h** — even if 30m has a marginally higher PF. The **portfolio context** should override the **individual PF** when they conflict.

**Refined merge policy (rule 3.2 extended):**

1. Deduplicate by symbol → keep the timeframe with the **highest `pf_oos`**, **unless** that timeframe is **redundant** at the portfolio level (corr > 0.85 with a higher-PF asset in the same timeframe) and another timeframe for the same symbol is **not** redundant.
2. If both timeframes are redundant, keep the one with the **higher `pf_oos`**.
3. If neither is redundant, keep the one with the **higher `pf_oos`**.

This makes the merge **portfolio-aware** rather than **PF-only**.

---

## Part 10 — Why This Architecture?

### 10.1 Why must Scanner Lab work this way?

Because **research and production have different cost structures and different error costs**. Research can afford to be **slow** (run once per timeframe, validate with PBO/DSR/CPCV, take hours). Production must be **fast and predictable** (run every 15 minutes, apply a fixed YAML, emit signals). Mixing them — as the previous repo did — forces production to pay the research cost **on every run**, and makes research **contaminated** by production pressure. The Lab's job is to **produce evidence**; the scanner's job is to **consume it**.

### 10.2 Why must Scanner Run be separated from research?

Because **the scanner is a pure function of the YAML**. If the scanner could **optimize**, it would be **re-running research at production time** — exactly the overfitting risk the Lab is designed to eliminate. Separating them means the scanner's behavior is **determined** by the YAML, **not** by runtime adaptation. This makes the scanner **predictable**, **reproducible**, and **auditable**: given the YAML and the data, the signals are determined.

### 10.3 Why not keep the previous design?

Because the previous design had **structural** limitations that could not be fixed **in place** without breaking compatibility:

- `dsr: 0.0` across all assets (VERIFIED) — the DSR was **dead**.
- Qualitative WFO — **no degradation measure**.
- MTF overwrite — evidence **lost**.
- Boolean conjunction — **rigid** and **non-discriminative**.
- No portfolio analysis — **blind** to redundancy and marginal contribution.
- Duplicated TA logic — **drift risk**.

These are **architectural** problems, not **bug** fixes. Fixing them in place would have required **changing the YAML schema** (incompatible with the old scanner), **adding new modules** (violating the "no new modules" constraint), and **re-validating the entire universe** (a migration by another name). A **new repository** makes the migration **explicit**, **reversible**, and **auditable**.

### 10.4 Why does this architecture facilitate future evolution?

Because **each concern has a home**:

| To add... | Modify... | No other file changes |
|---|---|---|
| New indicator | `ta_engine.py` | ✅ |
| New metric | `math_validation.py` | ✅ |
| New exit logic | `execution_engine.py` | ✅ |
| New filter | `ta_engine.py` or `scanner_engine.py` | ✅ |
| New comparison | `scanner_lab_v2.py` | ✅ |
| New visualization | `streamlit_app.py` | ✅ |

The **single-responsibility** structure means a change is **localized** and its **blast radius** is known in advance.

### 10.5 Why does it improve maintainability?

Because **the coherence invariant is enforced by imports, not by discipline**. `scanner_lab_v2.py` and `scanner_engine.py` both `from ta_engine import compute_dog_score`. If the Dog Score changes, **both** change. The previous repo's coherence depended on a developer remembering to update **both** copies — a **latent** bug that surfaces only when the copies diverge. The new repo **cannot** diverge without a **visible** import change.

### 10.6 Why does it improve reproducibility?

Because **every run is stamped and hashed**. The Lab writes `research_report_<stamp>.json` with the config; the master evidence has `config_hash`; the MC/Bootstrap have **fixed seeds**. Given the same data and the same config, the results are **deterministic**. The previous repo had no `config_hash` and no seed documentation for MC/Bootstrap — the results were **reproducible only if the environment was identical**, which is not a guarantee.

### 10.7 Why does it simplify the scanner?

Because **the scanner no longer contains logic that can be wrong in a way that is hard to detect**. A scanner that only applies the YAML has a **small** set of failure modes: data fetch failure, TA computation failure, YAML schema mismatch. A scanner that also optimizes has **all of those plus** the failure modes of the optimizer (convergence, overfitting, runtime adaptation). The new scanner's failure modes are **enumerable**; the old scanner's were **not**.

### 10.8 Why does it facilitate new research?

Because **the Lab is a composition of reusable functions**. Want to test a new exit variant? Call `execution_engine.simulate_short` with different parameters; the rest of the pipeline (`ta_engine`, `math_validation`, `evidence_layers`) is **unchanged**. Want to test a new validation method? Add a function to `math_validation.py`; the Lab calls it alongside the existing ones. The previous repo's research was **bounded by the lab's internal structure**; the new repo's research is **bounded only by the module interfaces**.

---

## Final Recommendations

1. **Execute the Lab per timeframe, all assets, in independent runs.** This maximizes statistical power per run while respecting the 5-hour limit and isolating rate-limit risk to the low-timeframe runs.
2. **Never run with fewer than 5 assets.** PBO and portfolio LOO require a minimum mass; below that, the evidence is **not** statistically meaningful.
3. **Merge YAMLs with a deterministic, portfolio-aware policy.** Deduplicate by symbol using `pf_oos` as the primary tie-breaker, but **override** when the higher-PF timeframe is **redundant** at the portfolio level.
4. **Keep three layers of knowledge**: run evidence (JSON/CSV per run), master evidence (append-only CSV), operational config (merged YAML). The first is **raw**; the second is **queryable**; the third is **operational**.
5. **Validate the migration with V1–V4 and V6–V7 before using the new scanner in production.** V1–V3 confirm TA/execution/MTF coherence; V4 confirms schema compatibility; V6–V7 confirm DSR and WFE are **alive**.
6. **Compare scanners on 7 dimensions, not 2.** PF and WR alone are insufficient; stability, robustness, frequency, cross-TF consistency, and portfolio behavior are **equally important**.
7. **Pre-register the comparison rule.** State before looking at the results what would make Scanner A "superior"; otherwise, the comparison is **post-hoc rationalization**.
8. **Use CPCV, not just WFO, for the final validation.** The literature is clear: CPCV produces **multiple OOS paths** and **lower PBO / superior DSR** compared to Walk-Forward. The new repo has `cpcv` and `purged_split`; **use them** on the final approved universe.
9. **Report WFE as a continuous metric**, not a label. The previous `wfo_consistency` was qualitative; the new `wfe` is a **number** (`PF_OOS / PF_IS`). Report it **per fold** and **aggregated**.
10. **Treat the previous repository as a historical reference, not a competitor.** The comparison is **evidence**, not a **contest**. The goal is to **demonstrate** that the new architecture **preserves** what worked (Dog Score, MTF filter, exit logic) and **fixes** what was broken (DSR, WFE, MTF storage, boolean rigidity, missing portfolio analysis).

**The migration is justified if and only if the validation protocol (Part 8) passes and the signal comparison (Part 7) shows the new scanner is **not worse** on the 7 dimensions — and **better** on at least the dimensions the migration was designed to improve (DSR, WFE, portfolio evidence).** Anything else is **unverified**.
