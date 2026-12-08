import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium", app_title="VTP impact on forecast accuracy")


@app.cell
def _():
    import concurrent.futures
    import json
    import pathlib
    import urllib.request
    from datetime import date, timedelta

    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl
    from plotly.subplots import make_subplots

    return concurrent, date, go, json, make_subplots, mo, pathlib, pl, timedelta, urllib


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # How a VTP's turn-down changed our forecast error and our settled imbalance

    A Virtual Trading Party (VTP) has been turning down demand at this customer's site under
    P415. Most of its activity starts on **21 September 2026**, at the same times every day. This
    report covers each MPAN separately and shows four things:

    1. how the turn-down (and the rebound after it) reshapes the daily consumption profile;
    2. why **forecast error** (forecast vs metered consumption) and **settled imbalance**
       (forecast vs metered consumption *plus* the VTP's delivered volume, which is what we are
       settled on) move in **opposite directions** once our forecast learns the new profile;
    3. how the **25 October clock change** moved the turn-down onto different settlement periods
       and briefly brought the forecast error back;
    4. roughly what it cost, using Elexon system prices and the Market Index Price.

    **Sign convention:** every error is *forecast − actual*, so a **positive value means we were
    long** (hedged more than we were settled on) and **negative means short**.

    <details><summary>How to run this notebook</summary>

    1. Build `combined_df` in the cell below (any code you like, e.g. a database query).
    2. Check the dates in the configuration cell.
    3. Run all cells. To share it, export to HTML with
       `marimo export html vtp_forecast_impact.py -o vtp_report.html --no-include-code`.

    </details>
    """)
    return


@app.cell
def _():
    # Your own setup code (imports, database connections, helpers) can go here.
    return


@app.cell
def _(pl):
    # ── BUILD THE DATA HERE ────────────────────────────────────────────────────────
    # Create a polars DataFrame called `combined_df` with these columns:
    #   mpan (str), settlementdate (date), settlementperiod (int), consumption (kWh),
    #   fc_kWh (kWh), dt_local, dt_utc, settlementruntype,
    #   secondaryhhdeliveredvolumesnonlosses (MWh, positive = turn-down)
    # e.g. combined_df = pl.read_parquet("combined_df.parquet")
    combined_df = None
    return (combined_df,)


@app.cell
def _(date, pathlib):
    # ── CONFIGURATION ─────────────────────────────────────────────────────────────
    BASELINE_START = date(2026, 1, 1)
    # Site anomaly (load collapse late Aug) and the flat forecast up to 20 Sep: shaded and excluded.
    ANOMALY_START = date(2026, 8, 26)
    ANOMALY_END = date(2026, 9, 20)
    VTP_START = date(2026, 9, 21)  # start of the regular VTP turn-down
    CLOCK_CHANGE = date(2026, 10, 25)  # BST -> GMT
    TIMELINE_START = date(2026, 7, 1)  # first day shown on the timeline charts

    # The forecast has "adapted" once its daily absolute error is back to normal: the first day
    # (after VTP_START, and again after CLOCK_CHANGE) that starts CATCHUP_RUN_DAYS days in a row at or
    # below the RECOVERY_QUANTILE of the daily absolute error in the clean baseline weeks.
    RECOVERY_QUANTILE = 0.95
    CATCHUP_RUN_DAYS = 3
    # If the MPANs' detected dates are this close, both MPANs use the later date.
    SHARE_PHASES_WITHIN_DAYS = 2
    # Manual overrides, per MPAN or "*" for all, e.g.
    # {"*": {"adapted": date(2026, 10, 3), "readapted": date(2026, 11, 2)}}
    CATCHUP_OVERRIDES = {}

    # A time of day counts as a regular turn-down slot if the VTP is active there on at least this
    # share of days.
    TYPICAL_SLOT_SHARE = 0.5
    # Rebound: non-VTP times of day within this many hours of a turn-down slot, where consumption
    # sits at least REBOUND_MIN_UPLIFT above the pre-VTP profile for the same weekday and time.
    PROFILE_WEEKS = 8  # clean weeks before ANOMALY_START used as the pre-VTP profile
    REBOUND_WINDOW_HOURS = 4
    REBOUND_MIN_UPLIFT = 0.10

    # System Sell Price and Market Index Price (APX) from Elexon's public API, cached on disk.
    FETCH_PRICES = True
    PRICE_CACHE = pathlib.Path("elexon_prices_cache.parquet")
    return (
        ANOMALY_END,
        ANOMALY_START,
        BASELINE_START,
        CATCHUP_OVERRIDES,
        CATCHUP_RUN_DAYS,
        CLOCK_CHANGE,
        FETCH_PRICES,
        PRICE_CACHE,
        PROFILE_WEEKS,
        REBOUND_MIN_UPLIFT,
        REBOUND_WINDOW_HOURS,
        RECOVERY_QUANTILE,
        SHARE_PHASES_WITHIN_DAYS,
        TIMELINE_START,
        TYPICAL_SLOT_SHARE,
        VTP_START,
    )


@app.cell(hide_code=True)
def _(hh, mo, pl, prep_notes, price_note):
    _by = (
        hh.group_by("mpan")
        .agg(
            first=pl.col("settlementdate").min(),
            last=pl.col("settlementdate").max(),
            half_hours=pl.len(),
            vtp_MWh=(pl.col("vtp_kWh").sum() / 1000).round(1),
            vtp_half_hours=(pl.col("vtp_kWh") > 0).sum(),
        )
        .sort("mpan")
    )
    _lines = "\n".join(f"- {n}" for n in prep_notes + [price_note])
    mo.accordion(
        {
            "Data checks": mo.vstack(
                [mo.md(_lines), mo.ui.table(_by, selection=None, pagination=False)]
            )
        }
    )
    return


@app.cell(hide_code=True)
def _(
    clock_test,
    headline,
    mo,
    money_table,
    mpans,
    pl,
    rebound_summary,
    show_table,
):
    def _val(table, mpan, phase, col):
        if table is None:
            return None
        _r = table.filter((pl.col("mpan") == mpan) & (pl.col("phase") == phase))
        return _r[col][0] if _r.height else None

    def _f(x):
        return "n/a" if x is None else f"{x:.2f}"

    def _side(x):
        if x is None:
            return "n/a"
        if abs(x) < 0.005:
            return "0.00"
        return f"{abs(x):.2f} {'long' if x > 0 else 'short'}"

    def _gbp(x):
        if x is None:
            return "n/a"
        return f"{'−' if x < 0 else '+'}£{abs(x):,.0f}"

    def _span(m, phase):
        _a, _b = _val(headline, m, phase, "first"), _val(headline, m, phase, "last")
        if _a is None:
            return None
        return f"{_a:%d %b}–{_b:%d %b}"

    _P = ["Baseline", "VTP – forecast learning", "VTP – forecast adapted",
          "Clock change – re-learning", "Clock change – re-adapted"]
    _PN = ["baseline", "learning", "adapted", "re-learning", "re-adapted"]

    def _chain(m, col, fmt, bold):
        _parts = []
        for _p, _n in zip(_P, _PN):
            _v = fmt(_val(headline, m, _p, col))
            _parts.append(f"**{_v}** {_n}" if _n in bold else f"{_v} {_n}")
        return " → ".join(_parts)

    _blocks = []
    for _m in mpans:
        _ct = clock_test.filter(pl.col("mpan") == _m).row(0, named=True)
        _rb = rebound_summary.filter(
            (pl.col("mpan") == _m) & (pl.col("regime") == "Before clock change")
        )
        _rb = _rb.row(0, named=True) if _rb.height else None
        _spans = ", ".join(
            f"{_n} {_span(_m, _p)}" for _p, _n in zip(_P[1:], _PN[1:]) if _span(_m, _p)
        )
        _vtp = _val(headline, _m, _P[2], "vtp_MWh")
        _st = _val(headline, _m, _P[2], "settled_MWh")
        _warn = []
        for _p, _n in zip(_P[1:], _PN[1:]):
            _days = _val(headline, _m, _p, "days")
            _pv = _val(headline, _m, _p, "vtp_MWh")
            if _days is None:
                continue
            if _days < 3:
                _warn.append(f"the {_n} phase covers only {_days} day(s)")
            elif _vtp and _pv is not None and _pv < 0.25 * _vtp:
                _warn.append(
                    f"the VTP was barely active in the {_n} phase ({_pv:.2f} MWh/day against "
                    f"{_vtp:.2f} once adapted)"
                )
        _tx = [
            f"### MPAN {_m}",
            f"- **Phases:** {_spans}.",
            f"- **Turn-down:** {_f(_vtp)} MWh/day on average, {_ct['local_before']} local time "
            f"before the clock change and {_ct['local_after']} after. {_ct['verdict']}.",
            "- **Forecast error** (absolute, against metered consumption, MWh/day): "
            + _chain(_m, "fc_err_abs_MWh", _f, {"learning", "re-learning"})
            + ".",
            "- **Settled imbalance** (net, against metered + VTP volume, MWh/day): "
            + _chain(_m, "settled_MWh", _side, {"adapted", "re-adapted"})
            + ".",
        ]
        _a0, _a1, _a2 = (_val(headline, _m, _p, "fc_err_abs_MWh") for _p in _P[:3])
        if None not in (_a0, _a1, _a2) and _a1 > 1.5 * _a0 and _a2 < 0.7 * _a1:
            _tx.append(
                f"- The forecast error jumped to {_a1 / _a0:.1f}× its baseline when the VTP "
                "started, then fell back once the forecast had learned the new pattern."
            )
        if _vtp and _st is not None and _st < 0:
            _tx.append(
                f"- Once the forecast had adapted, we were short by **{-_st / _vtp:.0%} of the "
                "VTP's daily volume**: the forecast learned a dip that settlement adds back."
            )
        _la = _val(headline, _m, _P[1], "settled_abs_MWh")
        _lf = _val(headline, _m, _P[1], "fc_err_abs_MWh")
        if _la is not None and _lf is not None and _la < _lf:
            _tx.append(
                f"- While the forecast was still learning, the settled position was closer than "
                f"the meter suggested: absolute settled imbalance {_f(_la)} MWh/day against "
                f"absolute forecast error {_f(_lf)}."
            )
        if _rb is not None and _rb["rebound_share"] is not None:
            _tx.append(
                f"- **Rebound:** about **{_rb['rebound_share']:.0%}** of the energy turned down "
                f"came back as extra consumption ({_rb['rebound_window']} local). It is not "
                "part of the VTP's delivered volume, so it stays in our position."
            )
        if money_table is not None:
            _tx.append(
                "- **Settled imbalance against market price** (£/day, negative = cost): "
                + " → ".join(
                    f"{_gbp(_val(money_table, _m, _p, 'settled_vs_mkt_gbp'))} {_n}"
                    for _p, _n in zip(_P, _PN)
                )
                + "."
            )
        _blocks.append(mo.md("\n".join(_tx)))
        if _warn:
            _blocks.append(
                mo.callout(
                    mo.md(
                        f"**Check the phase dates for {_m}:** " + "; ".join(_warn) + ". "
                        "Look at the catch-up chart and table in section 3 and, if needed, set the "
                        "dates in `CATCHUP_OVERRIDES` in the configuration cell."
                    ),
                    kind="warn",
                )
            )

    mo.vstack(
        [
            mo.md("## Summary"),
            mo.callout(
                mo.md(
                    "**The key point.** Our forecast is trained on *metered* consumption, so it "
                    "learns the VTP's daily dip within a couple of weeks and the classic forecast "
                    "error falls back to normal. But under P415 we are settled on metered "
                    "consumption **plus** the VTP's delivered volume. Once the forecast has learned "
                    "the dip, we are under-hedged by about the VTP's volume every day. The better "
                    "the forecast fits the meter, the larger the settled imbalance."
                ),
                kind="info",
            ),
            *_blocks,
            mo.md(
                "**Average per day, by phase** (MWh/day; net: positive = long, negative = "
                "short; absolute = sum of each half-hour's absolute error)"
            ),
            show_table(headline),
        ]
    )
    return


@app.cell(hide_code=True)
def _(
    COLORS,
    TURN_FILL,
    REBOUND_FILL,
    hh_p,
    make_subplots,
    mo,
    mpans,
    pl,
    profile,
    rebound_slots,
    rebound_summary,
    runs,
    show_table,
    slot_axis,
    style,
    td_slots,
    go,
):
    _regimes = ["Before clock change", "After clock change"]
    _adapted = {
        "Before clock change": "VTP – forecast adapted",
        "After clock change": "Clock change – re-adapted",
    }
    _fig = make_subplots(
        rows=len(mpans),
        cols=2,
        shared_yaxes=True,
        horizontal_spacing=0.04,
        vertical_spacing=0.12,
        subplot_titles=[f"{_m}: {_r.lower()}" for _m in mpans for _r in _regimes],
    )
    for _i, _m in enumerate(mpans, start=1):
        _base = (
            profile.filter(pl.col("mpan") == _m)
            .group_by("slot_local")
            .agg(pl.col("base_kWh").mean())
            .sort("slot_local")
        )
        for _j, _reg in enumerate(_regimes, start=1):
            _r = hh_p.filter((pl.col("mpan") == _m) & (pl.col("regime") == _reg))
            if _r.height == 0:
                continue
            _p = (
                _r.group_by("slot_local")
                .agg(pl.col("consumption").mean(), pl.col("counterfactual").mean())
                .sort("slot_local")
            )
            _fa = _r.filter(pl.col("phase") == _adapted[_reg])
            _fa = _fa if _fa.height else _r
            _f = _fa.group_by("slot_local").agg(pl.col("fc_kWh").mean()).sort("slot_local")
            _first = _i == 1 and _j == 1
            for _x, _y, _name, _col, _dash in [
                (_base["slot_local"], _base["base_kWh"], "Pre-VTP profile", COLORS["baseline"], "dot"),
                (_p["slot_local"], _p["consumption"], "Metered consumption", COLORS["fc_err"], "solid"),
                (_p["slot_local"], _p["counterfactual"], "Settled volume (metered + VTP)", COLORS["settled"], "dash"),
                (_f["slot_local"], _f["fc_kWh"], "Forecast (once adapted)", COLORS["ink"], "solid"),
            ]:
                _fig.add_trace(
                    go.Scatter(
                        x=_x,
                        y=_y,
                        name=_name,
                        legendgroup=_name,
                        showlegend=_first,
                        line=dict(color=_col, width=2, dash=_dash),
                        hovertemplate="%{y:.0f} kWh",
                    ),
                    row=_i,
                    col=_j,
                )
            _td = td_slots.filter(
                (pl.col("mpan") == _m)
                & (pl.col("regime") == _reg)
                & (pl.col("clock") == "local")
                & pl.col("typical")
            )["slot"].to_list()
            _rs = rebound_slots.filter(
                (pl.col("mpan") == _m) & (pl.col("regime") == _reg) & pl.col("is_rebound")
            )["slot_local"].to_list()
            for _slots, _fill in [(_td, TURN_FILL), (_rs, REBOUND_FILL)]:
                for _a, _b in runs(_slots):
                    _fig.add_vrect(
                        x0=_a - 0.5, x1=_b + 0.5, fillcolor=_fill, line_width=0,
                        layer="below", row=_i, col=_j,
                    )
    slot_axis(_fig)
    _fig.update_yaxes(title_text="kWh per half-hour", col=1)
    style(_fig, "Average daily profile (local time)", 380 * len(mpans) + 80)

    mo.vstack(
        [
            mo.md(
                """
    ## 1. What the VTP does to the load

    Each panel is an average day. **Green bands** are the half-hours the VTP regularly turns
    down. **Purple bands** are the rebound: half-hours near the turn-down where consumption is
    clearly above the pre-VTP profile for the same weekday and time.

    - The **gap between the black forecast and the blue metered line** is the old-style forecast
      error. Once the forecast has adapted, it is small.
    - The **gap between the black forecast and the orange settled volume** is what we are settled
      on. In the turn-down half-hours it is about the size of the VTP's volume.
    - The rebound pushes metered consumption *above* normal. The VTP is not responsible for it
      and it is not added back, so we have to forecast it ourselves.
    """
            ),
            _fig,
            mo.md("**Turn-down and rebound by regime** (energy totals over each regime)"),
            show_table(rebound_summary),
        ]
    )
    return


@app.cell(hide_code=True)
def _(
    ANALYSIS_PHASES,
    COLORS,
    TIMELINE_START,
    daily,
    go,
    make_subplots,
    mo,
    mpans,
    pl,
    shade_phases,
    style,
):
    _rows = []
    for _m in mpans:
        _rows += [f"{_m}: net (MWh/day)", f"{_m}: absolute (MWh/day)"]
    _fig = make_subplots(
        rows=len(_rows), cols=1, shared_xaxes=True, vertical_spacing=0.05, subplot_titles=_rows
    )
    for _i, _m in enumerate(mpans):
        _d = (
            daily.filter((pl.col("mpan") == _m) & (pl.col("settlementdate") >= TIMELINE_START))
            .sort("settlementdate")
            .with_columns(
                # excluded days are left blank so they don't set the scale
                pl.when(pl.col("phase").cast(pl.String).is_in(ANALYSIS_PHASES))
                .then(pl.col(c))
                .alias(c)
                for c in ["fc_err_MWh", "fc_err_abs_MWh", "settled_MWh", "settled_abs_MWh"]
            )
        )
        for _k, (_suffix, _row) in enumerate([("_MWh", 2 * _i + 1), ("_abs_MWh", 2 * _i + 2)]):
            for _col, _name, _color in [
                ("fc_err", "Forecast error (vs metered)", COLORS["fc_err"]),
                ("settled", "Settled imbalance (vs metered + VTP)", COLORS["settled"]),
            ]:
                _fig.add_trace(
                    go.Scatter(
                        x=_d["settlementdate"],
                        y=_d[_col + _suffix],
                        name=_name,
                        legendgroup=_name,
                        showlegend=(_i == 0 and _k == 0),
                        line=dict(color=_color, width=2),
                        hovertemplate="%{y:.2f} MWh",
                    ),
                    row=_row,
                    col=1,
                )
            shade_phases(_fig, _m, _row, labels=(_row == 1), start=TIMELINE_START)
    style(_fig, "Daily forecast error vs settled imbalance", 260 * len(_rows) + 120)

    mo.vstack(
        [
            mo.md(
                """
    ## 2. Same MPAN, two answers

    **Blue** is the forecast error against metered consumption: the measure a forecasting team
    normally watches. **Orange** is the settled imbalance against metered consumption plus the
    VTP's delivered volume: what we actually pay for.

    - **Learning** (red-shaded, from 21 Sep): the forecast still expects normal load, so the blue
      error goes strongly long while the orange settled imbalance stays small.
    - **Adapted:** the blue error returns to normal, but the orange line moves short by about the
      VTP's daily volume, and stays there.
    - **Clock change** (second red band): the turn-down moves to different settlement periods. In
      the *net* rows the errors partly cancel within the day (short where the forecast still
      expects the dip, long where the dip now is). The *absolute* rows show the mismatch.
    - Grey bands are excluded (site anomaly and flat forecast) and left blank.
    """
            ),
            _fig,
        ]
    )
    return


@app.cell(hide_code=True)
def _(
    CATCHUP_RUN_DAYS,
    COLORS,
    RECOVERY_QUANTILE,
    VTP_START,
    catchup,
    daily_error,
    daily_learning,
    go,
    make_subplots,
    mo,
    mpans,
    pl,
    show_table,
    style,
    timedelta,
):
    _titles = []
    for _m in mpans:
        _titles += [
            f"{_m}: daily absolute forecast error (MWh/day)",
            f"{_m}: dip in turn-down half-hours (MWh/day)",
        ]
    _fig = make_subplots(
        rows=2 * len(mpans), cols=1, shared_xaxes=True, vertical_spacing=0.06, subplot_titles=_titles
    )
    _from = VTP_START - timedelta(days=14)
    for _i, _m in enumerate(mpans):
        _e = daily_error.filter(
            (pl.col("mpan") == _m) & (pl.col("settlementdate") >= _from)
        ).sort("settlementdate")
        _fig.add_trace(
            go.Scatter(
                x=_e["settlementdate"], y=_e["abs_err_MWh"], name="Absolute forecast error",
                legendgroup="err", showlegend=_i == 0, line=dict(color=COLORS["fc_err"], width=2),
                hovertemplate="%{y:.2f} MWh",
            ),
            row=2 * _i + 1, col=1,
        )
        if _e.height and _e["threshold_MWh"][0] is not None:
            _fig.add_hline(
                y=_e["threshold_MWh"][0], line=dict(color=COLORS["ink2"], dash="dot", width=1),
                annotation_text="normal (baseline)", annotation_position="bottom right",
                annotation_font=dict(size=11, color=COLORS["ink2"]),
                row=2 * _i + 1, col=1,
            )
        _d = daily_learning.filter(pl.col("mpan") == _m).sort("settlementdate")
        for _col, _name, _color in [
            ("actual_dip_MWh", "Actual dip (VTP delivered volume)", COLORS["settled"]),
            ("fc_dip_MWh", "Dip in our forecast", COLORS["ink"]),
        ]:
            _fig.add_trace(
                go.Scatter(
                    x=_d["settlementdate"], y=_d[_col], name=_name, legendgroup=_name,
                    showlegend=_i == 0, line=dict(color=_color, width=2),
                    hovertemplate="%{y:.2f} MWh",
                ),
                row=2 * _i + 2, col=1,
            )
        _cu = catchup.filter(pl.col("mpan") == _m).row(0, named=True)
        for _key in ("adapted_used", "readapted_used"):
            if _cu[_key] is not None:
                for _r in (2 * _i + 1, 2 * _i + 2):
                    _fig.add_vline(
                        x=_cu[_key].isoformat(), line=dict(color=COLORS["ink2"], dash="dash", width=1),
                        row=_r, col=1,
                    )
    style(_fig, "When the forecast caught up", 240 * 2 * len(mpans) + 120)

    mo.vstack(
        [
            mo.md(
                f"""
    ## 3. When the forecast caught up

    The top chart for each MPAN is the **daily absolute forecast error**: the sum over the day of
    |forecast − metered| in every half-hour. It is the daily version of the error spikes on a
    half-hourly chart. The dotted line is **normal**: the {RECOVERY_QUANTILE:.0%} percentile of the
    same measure in the clean weeks before the VTP started.

    The forecast has **adapted** (dashed lines) on the first day the error is back at or below
    normal for {CATCHUP_RUN_DAYS} days in a row. That is looked for once from 21 September and
    again from the clock change.

    The lower chart shows why the error falls. It compares the **actual dip** in the turn-down
    half-hours (the VTP's delivered volume) with the **dip in our forecast** (settled volume −
    forecast). The two meet once the forecast has learned the new pattern.
    """
            ),
            _fig,
            mo.md("**Phase dates used** (you can override them in the configuration cell)"),
            show_table(catchup),
        ]
    )
    return


@app.cell(hide_code=True)
def _(
    CLOCK_CHANGE,
    VTP_START,
    clock_test,
    go,
    hh_p,
    make_subplots,
    mo,
    mpans,
    pl,
    show_table,
    slot_label,
    style,
    timedelta,
):
    _start = VTP_START - timedelta(days=14)
    _seq = [[0, "#f7fbff"], [0.25, "#cce3fd"], [0.5, "#84b9f3"], [0.75, "#2370cd"], [1, "#0e3d7e"]]
    _div = [[0, "#a8191a"], [0.25, "#ec4647"], [0.5, "#efefef"], [0.75, "#519ced"], [1, "#1757ac"]]

    def _grid(df, slot_col, val):
        _dates = sorted(df["settlementdate"].unique().to_list())
        _g = df.group_by("settlementdate", slot_col).agg(pl.col(val).mean())
        _lk = {(a, b): c for a, b, c in _g.iter_rows()}
        _z = [[_lk.get((d, s)) for d in _dates] for s in range(48)]
        return _dates, _z

    _figs = []
    for _m in mpans:
        _d = hh_p.filter((pl.col("mpan") == _m) & (pl.col("settlementdate") >= _start))
        _lim = _d["fc_err"].abs().quantile(0.99) or 1
        _fig = make_subplots(
            rows=2, cols=2, shared_xaxes=True, shared_yaxes=True,
            horizontal_spacing=0.03, vertical_spacing=0.1,
            subplot_titles=[
                "VTP turn-down, local time (kWh)", "VTP turn-down, UTC (kWh)",
                "Forecast error, local time (kWh)", "Forecast error, UTC (kWh)",
            ],
        )
        for _c, _slot in enumerate(["slot_local", "slot_utc"], start=1):
            _x, _z = _grid(_d, _slot, "vtp_kWh")
            _fig.add_trace(
                go.Heatmap(
                    x=_x, y=list(range(48)), z=_z, colorscale=_seq, zmin=0,
                    showscale=_c == 2, colorbar=dict(len=0.42, y=0.79, title="kWh"),
                    hovertemplate="%{x}<br>%{y}<br>%{z:.0f} kWh<extra></extra>",
                ),
                row=1, col=_c,
            )
            _x, _z = _grid(_d, _slot, "fc_err")
            _fig.add_trace(
                go.Heatmap(
                    x=_x, y=list(range(48)), z=_z, colorscale=_div, zmid=0,
                    zmin=-_lim, zmax=_lim, showscale=_c == 2,
                    colorbar=dict(len=0.42, y=0.21, title="kWh<br>(+ long)"),
                    hovertemplate="%{x}<br>%{y}<br>%{z:.0f} kWh<extra></extra>",
                ),
                row=2, col=_c,
            )
        _fig.update_yaxes(
            tickvals=list(range(0, 48, 4)), ticktext=[slot_label(s) for s in range(0, 48, 4)],
            autorange="reversed",
        )
        for _r in (1, 2):
            for _c in (1, 2):
                _fig.add_vline(
                    x=CLOCK_CHANGE.isoformat(), line=dict(color="#191919", dash="dot", width=1),
                    row=_r, col=_c,
                )
        style(_fig, f"{_m}: turn-down and forecast error by time of day", 760)
        _fig.update_layout(hovermode="closest")
        _figs.append(_fig)

    mo.vstack(
        [
            mo.md(
                """
    ## 4. The clock change

    Each column of pixels is one day, and each row is a half-hour of the day: local clock time on
    the left, UTC on the right. The dotted line is 25 October.

    If the VTP's turn-down band stays at the same height in **UTC** but steps across the line in
    **local time**, the VTP is running on UTC (or something that follows it). Our forecast works
    one settlement period at a time on local time, so after the clock change it expects the dip
    in the old periods (red: short) and misses it in the new ones (blue: long) until it re-learns.
    """
            ),
            show_table(clock_test),
            *_figs,
        ]
    )
    return


@app.cell(hide_code=True)
def _(ANALYSIS_PHASES, GROUP_COLORS, breakdown, go, headline, make_subplots, mo, mpans, pl, style):
    _short = {
        "Baseline": "Baseline",
        "VTP – forecast learning": "VTP:<br>learning",
        "VTP – forecast adapted": "VTP:<br>adapted",
        "Clock change – re-learning": "Clock change:<br>re-learning",
        "Clock change – re-adapted": "Clock change:<br>re-adapted",
    }
    _titles = []
    for _m in mpans:
        _titles += [f"{_m}: forecast error", f"{_m}: settled imbalance"]
    _fig = make_subplots(
        rows=len(mpans), cols=2, shared_yaxes=True, horizontal_spacing=0.04,
        vertical_spacing=0.14, subplot_titles=_titles,
    )
    for _i, _m in enumerate(mpans, start=1):
        _b = breakdown.filter(pl.col("mpan") == _m)
        _nd = {
            str(r["phase"]): r["days"]
            for r in headline.filter(pl.col("mpan") == _m).iter_rows(named=True)
        }
        _x = [f"{_short[p]}<br><span style=\"font-size:11px\">{_nd.get(p, 0)} days</span>" for p in ANALYSIS_PHASES]
        for _j, _meas in enumerate(["fc_err_MWh", "settled_MWh"], start=1):
            for _g in GROUP_COLORS:
                _s = {r["phase"]: r[_meas] for r in _b.filter(pl.col("group") == _g).iter_rows(named=True)}
                _fig.add_trace(
                    go.Bar(
                        x=_x,
                        y=[_s.get(p, 0.0) for p in ANALYSIS_PHASES],
                        name=_g, legendgroup=_g, showlegend=(_i == 1 and _j == 1),
                        marker=dict(color=GROUP_COLORS[_g], line=dict(color="#ffffff", width=2)),
                        hovertemplate="%{y:.2f} MWh/day",
                    ),
                    row=_i, col=_j,
                )
            _tot = _b.group_by("phase").agg(pl.col(_meas).sum())
            _t = {r[0]: r[1] for r in _tot.iter_rows()}
            _fig.add_trace(
                go.Scatter(
                    x=_x,
                    y=[_t.get(p) for p in ANALYSIS_PHASES],
                    mode="markers", name="Net total", legendgroup="tot",
                    showlegend=(_i == 1 and _j == 1),
                    marker=dict(symbol="diamond", size=10, color="#191919", line=dict(color="#ffffff", width=2)),
                    hovertemplate="%{y:.2f} MWh/day",
                ),
                row=_i, col=_j,
            )
    _fig.update_layout(barmode="relative")
    _fig.update_yaxes(title_text="MWh/day (+ long, − short)", col=1)
    style(_fig, "Where the imbalance comes from (average per day)", 380 * len(mpans) + 80)
    _fig.update_layout(hovermode="closest")

    mo.vstack(
        [
            mo.md(
                """
    ## 5. Where the imbalance comes from

    Each bar splits the average daily net error into:

    - **turn-down** half-hours, where the VTP was active;
    - **old turn-down times**, only after the clock change: the half-hours the VTP used before
      25 October and no longer uses, where the forecast still expects the dip until it re-learns;
    - **rebound** half-hours, where consumption is above normal near the turn-down;
    - **all other** half-hours.

    The diamond is the net total, and the number under each phase is how many days it covers.
    The two measures differ only by the VTP's volume. So if a phase's bars are the same under
    both, the VTP was barely active on those days, which usually means the phase dates need
    checking (section 3).

    Once the forecast has adapted, the settled imbalance in the turn-down half-hours is about the
    VTP's volume, and it is short. The rebound is the same under both measures, because no VTP
    volume is added back there.
    """
            ),
            _fig,
        ]
    )
    return


@app.cell(hide_code=True)
def _(
    COLORS,
    VTP_START,
    go,
    make_subplots,
    mo,
    money_daily,
    money_table,
    mpans,
    pl,
    price_note,
    shade_phases,
    show_table,
    style,
):
    if money_daily is None:
        _out = mo.vstack(
            [
                mo.md("## 6. What it cost"),
                mo.callout(mo.md(f"Price section skipped: {price_note}"), kind="warn"),
            ]
        )
    else:
        _fig = make_subplots(
            rows=len(mpans), cols=1, shared_xaxes=True, vertical_spacing=0.08,
            subplot_titles=[f"{_m}: cumulative £ against market price" for _m in mpans],
        )
        for _i, _m in enumerate(mpans, start=1):
            _d = (
                money_daily.filter(
                    (pl.col("mpan") == _m) & (pl.col("settlementdate") >= VTP_START)
                )
                .sort("settlementdate")
                .with_columns(pl.col("settled_vs_mkt_gbp", "fc_err_vs_mkt_gbp").cum_sum())
            )
            for _col, _name, _color, _dash in [
                ("settled_vs_mkt_gbp", "Settled imbalance (actual)", COLORS["settled"], "solid"),
                ("fc_err_vs_mkt_gbp", "Forecast error (if settled on metered volume)", COLORS["fc_err"], "dash"),
            ]:
                _fig.add_trace(
                    go.Scatter(
                        x=_d["settlementdate"], y=_d[_col], name=_name, legendgroup=_name,
                        showlegend=_i == 1, line=dict(color=_color, width=2, dash=_dash),
                        hovertemplate="£%{y:,.0f}",
                    ),
                    row=_i, col=1,
                )
            shade_phases(_fig, _m, _i, labels=_i == 1, start=VTP_START)
        _fig.update_yaxes(tickprefix="£", tickformat=",.0f")
        style(_fig, f"Cumulative £ against market price since {VTP_START:%d %b}", 330 * len(mpans) + 100)
        _out = mo.vstack(
            [
                mo.md(
                    f"""
    ## 6. What it cost

    We don't have the hedge prices here, so the money is shown two ways, for every half-hour:

    - **Cashflow:** imbalance MWh × System Sell Price. Long volume is sold at that price and
      short volume is bought at it. This is the literal settlement cashflow.
    - **Against market:** imbalance MWh × (System Sell Price − Market Index Price). Roughly,
      how much better or worse off we are than if that energy had been traded at market. Being
      short when the system price is above market, or long when it is below, shows as a cost.

    In both, **negative is money out**. The dashed line shows what the forecast error would have
    cost if we were settled on metered volume, for comparison.

    {price_note}
    """
                ),
                _fig,
                mo.md("**£ per day by phase**"),
                show_table(money_table),
            ]
        )
    _out
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 7. What this means for forecasting

    - **Forecast the settled volume, not the meter.** For MPANs with P415 activity, the volume we
      are settled on is metered consumption + the VTP's delivered volume. Training on metered
      actuals teaches the forecast a dip that settlement then adds back. Training on
      `consumption + secondary delivered volume` (once those volumes are published) would remove
      most of the short position seen after the forecast adapted.
    - **The rebound is ours.** Extra consumption after a turn-down is not covered by the VTP's
      delivered volume. A forecast of the settled volume still has to include it.
    - **Learning lag works both ways.** A forecast trained on actuals takes about two weeks to pick
      up a new pattern. Under P415 that lag *protected* us at the start and then exposed us once it
      closed. The same lag will reappear if the VTP stops, changes times, or moves at a clock change.
    - **Clock changes.** If the VTP runs on UTC, its turn-down moves by two settlement periods
      relative to local time twice a year. A forecast keyed on local settlement periods will
      mis-place it until it re-learns. Even a forecast of the settled volume still needs the rebound
      placed correctly.
    - **The volumes arrive late.** Secondary delivered volumes come with settlement runs, not in
      real time. Until they arrive, the share of metered consumption that will be added back has
      to be estimated, e.g. from the VTP's regular schedule.
    """)
    return


@app.cell(hide_code=True)
def _(COLORS, go, hh, mo, mpans, pl, style):
    if len(mpans) < 2:
        _out = mo.md("## 8. MPAN consistency check\n\nOnly one MPAN in the data, so nothing to compare.")
    else:
        _a, _b = mpans[0], mpans[1]
        _w = (
            hh.filter(pl.col("mpan").is_in([_a, _b]))
            .pivot(on="mpan", index="dt_utc", values="vtp_kWh", aggregate_function="sum")
            .fill_null(0.0)
            .filter((pl.col(_a) > 0) | (pl.col(_b) > 0))
        )
        _corr = _w.select(pl.corr(_a, _b)).item() if _w.height > 2 else None
        _mad = _w.select((pl.col(_a) - pl.col(_b)).abs().mean()).item() if _w.height else None
        _both = _w.filter((pl.col(_a) > 0) & (pl.col(_b) > 0)).height
        _hi = max(_w[_a].max() or 0, _w[_b].max() or 0)
        _fig = go.Figure(
            [
                go.Scatter(
                    x=[0, _hi], y=[0, _hi], mode="lines", name="Equal volumes",
                    line=dict(color=COLORS["ink2"], dash="dot", width=1), hoverinfo="skip",
                ),
                go.Scatter(
                    x=_w[_a], y=_w[_b], mode="markers", name="Half-hour with VTP activity",
                    marker=dict(size=8, color=COLORS["fc_err"], opacity=0.5, line=dict(color="#ffffff", width=1)),
                    hovertemplate=f"{_a}: %{{x:.0f}} kWh<br>{_b}: %{{y:.0f}} kWh<extra></extra>",
                ),
            ]
        )
        _fig.update_xaxes(title_text=f"{_a}: VTP kWh")
        _fig.update_yaxes(title_text=f"{_b}: VTP kWh", scaleanchor="x")
        style(_fig, "VTP delivered volume per half-hour: one MPAN against the other", 520)
        _fig.update_layout(hovermode="closest")
        _corr_txt = "n/a" if _corr is None else f"{_corr:.3f}"
        _mad_txt = "n/a" if _mad is None else f"{_mad:.1f}"
        _out = mo.vstack(
            [
                mo.md(
                    f"""
    ## 8. MPAN consistency check

    The two MPANs share a site and a load profile. Over the {_w.height:,} half-hours where
    either one had VTP activity ({_both:,} where both did), their delivered volumes have a
    correlation of **{_corr_txt}** and differ by **{_mad_txt} kWh** per half-hour on average.
    """
                ),
                _fig,
            ]
        )
    _out
    return


@app.cell(hide_code=True)
def _(
    ANOMALY_END,
    ANOMALY_START,
    BASELINE_START,
    CATCHUP_RUN_DAYS,
    CLOCK_CHANGE,
    PROFILE_WEEKS,
    REBOUND_MIN_UPLIFT,
    REBOUND_WINDOW_HOURS,
    RECOVERY_QUANTILE,
    TYPICAL_SLOT_SHARE,
    VTP_START,
    mo,
):
    mo.md(f"""
    ## Method and assumptions

    - **Data:** one row per MPAN and half-hour, latest settlement run. Consumption and forecast are
      in kWh. `secondaryhhdeliveredvolumesnonlosses` is in MWh (×1000 to get kWh) and positive when
      the VTP turned demand down. No turn-up is assumed.
    - **Settled volume** = metered consumption + VTP delivered volume (the P415 add-back to the
      supplier's position). **Forecast error** = forecast − metered consumption. **Settled
      imbalance** = forecast − settled volume. Positive = long.
    - **Phases** (per MPAN): *Baseline* {BASELINE_START:%d %b}–{ANOMALY_START:%d %b}, excluding
      days with early-summer VTP activity. *Excluded:* {ANOMALY_START:%d %b}–{ANOMALY_END:%d %b}
      (site anomaly and flat forecast). *Learning:* {VTP_START:%d %b} until the forecast adapts.
      *Adapted:* until {CLOCK_CHANGE:%d %b}. *Re-learning / re-adapted:* after the clock change. The
      forecast has adapted on the first day its daily absolute error (all half-hours) is back at or
      below the {RECOVERY_QUANTILE:.0%} percentile of the clean baseline weeks, and stays there for
      {CATCHUP_RUN_DAYS} days running.
    - **Turn-down times:** times of day where the VTP was active on at least
      {TYPICAL_SLOT_SHARE:.0%} of days, worked out separately before and after the clock change,
      in local time and in UTC.
    - **Old turn-down times:** after the clock change, the half-hours that were regular turn-down
      times before it but are not any more.
    - **Rebound:** half-hours without VTP activity, within {REBOUND_WINDOW_HOURS} h of a turn-down
      time, where average consumption is at least {REBOUND_MIN_UPLIFT:.0%} above the pre-VTP
      profile. That profile is the average for the same weekday and time over the {PROFILE_WEEKS}
      weeks before {ANOMALY_START:%d %b}. Rebound energy = consumption − that profile in those
      half-hours. In winter months that profile may understate the underlying load, so read the
      rebound share as approximate.
    - **Prices:** Elexon System Sell Price (= System Buy Price under the single price) and the APX
      Market Index Price, per settlement period. Half-hours with no Market Index Price (zero
      traded volume) are left out of the against-market £ figure.
    - **Time handling:** all time-of-day work uses `dt_utc`, converted to Europe/London where
      needed, so the 46- and 50-period clock-change days line up correctly.
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ---
    # Calculations

    Everything below works out the numbers used above. Nothing here needs editing.
    """)
    return


@app.cell
def _(mo, pl):
    COLORS = {
        "fc_err": "#257de0",
        "settled": "#f47230",
        "ink": "#191919",
        "ink2": "#666666",
        "grid": "#e7e7e7",
        "baseline": "#9c9c9c",
    }
    GROUP_COLORS = {
        "Turn-down": "#00b894",
        "Old turn-down times": "#f2a600",
        "Rebound": "#6a4ce2",
        "Other": "#c4c4c4",
    }
    TURN_FILL = "rgba(0,184,148,0.16)"
    REBOUND_FILL = "rgba(106,76,226,0.12)"

    def slot_label(s):
        return f"{s // 2:02d}:{(s % 2) * 30:02d}"

    def runs(slots):
        """Contiguous runs of half-hour slots, as (first, last) pairs."""
        _s = sorted(set(slots))
        _out = []
        for x in _s:
            if _out and x == _out[-1][1] + 1:
                _out[-1][1] = x
            else:
                _out.append([x, x])
        return [tuple(r) for r in _out]

    def fmt_runs(slots):
        if not slots:
            return "none"
        return ", ".join(f"{slot_label(a)}–{slot_label((b + 1) % 48)}" for a, b in runs(slots))

    def style(fig, title, height):
        fig.update_layout(
            template="plotly_white",
            title=dict(text=title, x=0.01, xanchor="left", yref="container", y=1 - 14 / height, yanchor="top", font=dict(size=16)),
            height=height,
            font=dict(color=COLORS["ink"], size=12),
            legend=dict(
                orientation="h", yref="container", y=1 - 44 / height, yanchor="top",
                x=0.01, xanchor="left", font=dict(color=COLORS["ink2"]),
            ),
            margin=dict(l=70, r=30, t=110, b=50),
            hovermode="x unified",
            plot_bgcolor="#ffffff",
        )
        fig.update_xaxes(gridcolor=COLORS["grid"], tickfont=dict(color=COLORS["ink2"]))
        fig.update_yaxes(gridcolor=COLORS["grid"], zerolinecolor="#b0b0b0", tickfont=dict(color=COLORS["ink2"]))
        fig.update_annotations(font=dict(size=12, color=COLORS["ink2"]))
        return fig

    def slot_axis(fig):
        fig.update_xaxes(
            tickvals=list(range(0, 48, 4)),
            ticktext=[slot_label(s) for s in range(0, 48, 4)],
            range=[-0.5, 47.5],
        )

    def show_table(df):
        if df is None:
            return mo.md("_No data._")
        _df = df.with_columns(pl.selectors.float().round(2))
        return mo.ui.table(_df, selection=None, pagination=False, show_column_summaries=False)

    return (
        COLORS,
        GROUP_COLORS,
        REBOUND_FILL,
        TURN_FILL,
        fmt_runs,
        runs,
        show_table,
        slot_axis,
        slot_label,
        style,
    )


@app.cell
def _(CLOCK_CHANGE, VTP_START, combined_df, mo, pl, timedelta):
    # ── Validate and prepare the half-hourly data ─────────────────────────────────
    _required = {
        "mpan", "settlementdate", "settlementperiod", "consumption", "fc_kWh", "dt_utc",
        "secondaryhhdeliveredvolumesnonlosses",
    }
    mo.stop(
        combined_df is None,
        mo.callout(
            mo.md("**No data yet.** Build `combined_df` in the data cell at the top, then run again."),
            kind="warn",
        ),
    )
    _missing = _required - set(combined_df.columns)
    mo.stop(
        bool(_missing),
        mo.callout(mo.md(f"`combined_df` is missing columns: `{sorted(_missing)}`"), kind="danger"),
    )

    prep_notes = []
    _df = combined_df.select(
        pl.col("mpan").cast(pl.String),
        pl.col("settlementdate").cast(pl.Date),
        pl.col("settlementperiod").cast(pl.Int16),
        pl.col("consumption").cast(pl.Float64),
        pl.col("fc_kWh").cast(pl.Float64),
        pl.col("dt_utc"),
        (pl.col("secondaryhhdeliveredvolumesnonlosses").cast(pl.Float64).fill_null(0.0) * 1000).alias("vtp_kWh"),
    )
    _tz = _df.schema["dt_utc"].time_zone
    _df = _df.with_columns(
        (
            pl.col("dt_utc").dt.replace_time_zone("UTC")
            if _tz is None
            else pl.col("dt_utc").dt.convert_time_zone("UTC")
        ).dt.cast_time_unit("us")
    )

    # Does dt_utc mark the start or the end of the half-hour? Compare with the settlement period.
    _midnight = (
        pl.col("settlementdate")
        .cast(pl.Datetime("us"))
        .dt.replace_time_zone("Europe/London")
        .dt.convert_time_zone("UTC")
    )
    _implied = (pl.col("dt_utc") - _midnight).dt.total_minutes() // 30 + 1
    _start_share, _end_share = _df.select(
        (_implied == pl.col("settlementperiod")).mean().alias("as_start"),
        (_implied == pl.col("settlementperiod") + 1).mean().alias("as_end"),
    ).row(0)
    if _start_share >= 0.99:
        prep_notes.append("`dt_utc` marks the start of each half-hour (matches `settlementperiod`).")
    elif _end_share >= 0.99:
        _df = _df.with_columns(pl.col("dt_utc") - timedelta(minutes=30))
        prep_notes.append("`dt_utc` marks the *end* of each half-hour, so it was moved back 30 minutes.")
    else:
        prep_notes.append(
            f"⚠️ `dt_utc` does not line up cleanly with `settlementperiod` "
            f"({_start_share:.1%} match as start, {_end_share:.1%} as end). Times of day may be off."
        )

    _dups = _df.height - _df.unique(["mpan", "dt_utc"]).height
    if _dups:
        prep_notes.append(f"⚠️ {_dups:,} duplicate MPAN/half-hour rows. They are kept, but should not be there.")
    _nulls = _df.select(pl.col("consumption", "fc_kWh").null_count()).row(0)
    if any(_nulls):
        prep_notes.append(
            f"⚠️ Missing values: consumption {_nulls[0]:,}, forecast {_nulls[1]:,} (ignored in sums)."
        )
    _neg = _df.filter(pl.col("vtp_kWh") < 0).height
    if _neg:
        prep_notes.append(f"⚠️ {_neg:,} half-hours have *negative* VTP volume (turn-up). They are kept as they are.")

    hh = (
        _df.with_columns(t_local=pl.col("dt_utc").dt.convert_time_zone("Europe/London"))
        .with_columns(
            slot_local=pl.col("t_local").dt.hour().cast(pl.Int16) * 2
            + pl.col("t_local").dt.minute().cast(pl.Int16) // 30,
            slot_utc=pl.col("dt_utc").dt.hour().cast(pl.Int16) * 2
            + pl.col("dt_utc").dt.minute().cast(pl.Int16) // 30,
            weekday=pl.col("settlementdate").dt.weekday(),
            counterfactual=pl.col("consumption") + pl.col("vtp_kWh"),
            fc_err=pl.col("fc_kWh") - pl.col("consumption"),
            settled_imb=pl.col("fc_kWh") - pl.col("consumption") - pl.col("vtp_kWh"),
            regime=pl.when(pl.col("settlementdate").is_between(VTP_START, CLOCK_CHANGE, closed="left"))
            .then(pl.lit("Before clock change"))
            .when(pl.col("settlementdate") >= CLOCK_CHANGE)
            .then(pl.lit("After clock change")),
        )
        .sort("mpan", "dt_utc")
    )
    mpans = sorted(hh["mpan"].unique().to_list())
    prep_notes.insert(0, f"{hh.height:,} half-hours across {len(mpans)} MPAN(s).")
    return hh, mpans, prep_notes


@app.cell
def _(TYPICAL_SLOT_SHARE, fmt_runs, hh, mpans, pl):
    # ── Regular turn-down times, local and UTC, before and after the clock change ──
    def _typical(slot_col, clock):
        return (
            hh.filter(pl.col("regime").is_not_null())
            .group_by("mpan", "regime", slot_col)
            .agg(
                active_share=(pl.col("vtp_kWh") > 0).mean(),
                mean_vtp_kWh=pl.col("vtp_kWh").mean(),
            )
            .rename({slot_col: "slot"})
            .with_columns(clock=pl.lit(clock))
        )

    td_slots = pl.concat([_typical("slot_local", "local"), _typical("slot_utc", "utc")]).with_columns(
        typical=pl.col("active_share") >= TYPICAL_SLOT_SHARE
    )

    def _set(m, clock, regime):
        return set(
            td_slots.filter(
                (pl.col("mpan") == m) & (pl.col("clock") == clock)
                & (pl.col("regime") == regime) & pl.col("typical")
            )["slot"].to_list()
        )

    def _jac(a, b):
        return len(a & b) / len(a | b) if (a | b) else None

    _rows = []
    for _m in mpans:
        _lb, _la = _set(_m, "local", "Before clock change"), _set(_m, "local", "After clock change")
        _ub, _ua = _set(_m, "utc", "Before clock change"), _set(_m, "utc", "After clock change")
        _jl, _ju = _jac(_lb, _la), _jac(_ub, _ua)
        _shift = (sum(_la) / len(_la) - sum(_lb) / len(_lb)) if (_la and _lb) else None
        if not _lb:
            _verdict = "No regular turn-down time found before the clock change"
        elif not _la:
            _verdict = "No regular turn-down after the clock change"
        elif _ju is not None and _ju >= 0.8 and _ju > (_jl or 0):
            _verdict = (
                f"The VTP runs on UTC, so in local time its turn-down moved "
                f"{abs(_shift):.0f} settlement periods {'earlier' if _shift < 0 else 'later'}"
            )
        elif _jl is not None and _jl >= 0.8 and _jl > (_ju or 0):
            _verdict = "The VTP runs on local time: same settlement periods after the clock change"
        else:
            _verdict = f"The pattern changed around the clock change (local shift about {_shift:+.1f} periods)"
        _rows.append(
            {
                "mpan": _m,
                "local_before": fmt_runs(_lb),
                "local_after": fmt_runs(_la),
                "utc_before": fmt_runs(_ub),
                "utc_after": fmt_runs(_ua),
                "overlap_local": _jl,
                "overlap_utc": _ju,
                "shift_periods": _shift,
                "verdict": _verdict,
            }
        )
    clock_test = pl.DataFrame(_rows, schema_overrides={"overlap_local": pl.Float64, "overlap_utc": pl.Float64, "shift_periods": pl.Float64})
    return clock_test, td_slots


@app.cell
def _(
    ANOMALY_START,
    PROFILE_WEEKS,
    REBOUND_MIN_UPLIFT,
    REBOUND_WINDOW_HOURS,
    fmt_runs,
    hh,
    pl,
    td_slots,
    timedelta,
):
    # ── Pre-VTP profile, rebound times and the turn-down / rebound / other groups ──
    _start = ANOMALY_START - timedelta(weeks=PROFILE_WEEKS)
    _vtp_days = (
        hh.group_by("mpan", "settlementdate")
        .agg(_any=(pl.col("vtp_kWh") > 0).any())
        .filter(pl.col("_any"))
        .select("mpan", "settlementdate")
    )
    profile = (
        hh.filter(pl.col("settlementdate").is_between(_start, ANOMALY_START, closed="left"))
        .join(_vtp_days, on=["mpan", "settlementdate"], how="anti")
        .group_by("mpan", "weekday", "slot_local")
        .agg(base_kWh=pl.col("consumption").mean())
    )
    _hb = hh.join(profile, on=["mpan", "weekday", "slot_local"], how="left")

    _typ = td_slots.filter((pl.col("clock") == "local") & pl.col("typical")).select(
        "mpan", "regime", td_slot="slot"
    )
    _uplift = (
        _hb.filter(pl.col("regime").is_not_null() & (pl.col("vtp_kWh") == 0))
        .group_by("mpan", "regime", "slot_local")
        .agg(
            uplift_kWh=(pl.col("consumption") - pl.col("base_kWh")).mean(),
            base_kWh=pl.col("base_kWh").mean(),
        )
    )
    _dist = (
        _uplift.select("mpan", "regime", "slot_local")
        .join(_typ, on=["mpan", "regime"], how="inner")
        .group_by("mpan", "regime", "slot_local")
        .agg(dist=(pl.col("slot_local") - pl.col("td_slot")).abs().min())
    )
    rebound_slots = _uplift.join(_dist, on=["mpan", "regime", "slot_local"], how="left").with_columns(
        is_rebound=(
            pl.col("dist").is_between(1, REBOUND_WINDOW_HOURS * 2)
            & (pl.col("uplift_kWh") > REBOUND_MIN_UPLIFT * pl.col("base_kWh"))
        ).fill_null(False)
    )
    _rb = rebound_slots.filter(pl.col("is_rebound")).select(
        "mpan", "regime", "slot_local", _rb=pl.lit(True)
    )
    # times the VTP used before the clock change but no longer uses after it: the forecast still
    # expects the dip there until it re-learns
    _old = (
        _typ.filter(pl.col("regime") == "Before clock change")
        .join(
            _typ.filter(pl.col("regime") == "After clock change"),
            on=["mpan", "td_slot"], how="anti",
        )
        .select("mpan", slot_local="td_slot", regime=pl.lit("After clock change"), _old=pl.lit(True))
    )
    hh_g = (
        _hb.join(_rb, on=["mpan", "regime", "slot_local"], how="left")
        .join(_old, on=["mpan", "regime", "slot_local"], how="left")
        .with_columns(
            group=pl.when(pl.col("vtp_kWh") > 0)
            .then(pl.lit("Turn-down"))
            .when(pl.col("_old"))
            .then(pl.lit("Old turn-down times"))
            .when(pl.col("_rb"))
            .then(pl.lit("Rebound"))
            .otherwise(pl.lit("Other"))
        )
        .drop("_rb", "_old")
    )

    _win = {
        (r["mpan"], r["regime"]): fmt_runs(r["slot_local"])
        for r in _rb.group_by("mpan", "regime").agg(pl.col("slot_local")).iter_rows(named=True)
    }
    rebound_summary = (
        hh_g.filter(pl.col("regime").is_not_null())
        .group_by("mpan", "regime")
        .agg(
            days=pl.col("settlementdate").n_unique(),
            turned_down_MWh=pl.col("vtp_kWh").sum() / 1000,
            rebound_MWh=(pl.col("consumption") - pl.col("base_kWh")).filter(pl.col("group") == "Rebound").sum() / 1000,
        )
        .with_columns(
            rebound_share=pl.when(pl.col("turned_down_MWh") > 0).then(
                pl.col("rebound_MWh") / pl.col("turned_down_MWh")
            ),
            rebound_window=pl.struct("mpan", "regime").map_elements(
                lambda s: _win.get((s["mpan"], s["regime"]), "none"), return_dtype=pl.String
            ),
        )
        .sort("mpan", pl.col("regime").cast(pl.Enum(["Before clock change", "After clock change"])))
    )
    return hh_g, profile, rebound_slots, rebound_summary


@app.cell
def _(
    ANOMALY_START,
    CATCHUP_OVERRIDES,
    CATCHUP_RUN_DAYS,
    CLOCK_CHANGE,
    PROFILE_WEEKS,
    RECOVERY_QUANTILE,
    SHARE_PHASES_WITHIN_DAYS,
    VTP_START,
    date,
    hh_g,
    mpans,
    pl,
    timedelta,
):
    # ── When the forecast error returned to normal: the catch-up dates ─────────────
    # Daily absolute forecast error, all half-hours (what you see as spikes on a half-hourly chart).
    daily_error = (
        hh_g.group_by("mpan", "settlementdate")
        .agg(
            abs_err_MWh=pl.col("fc_err").abs().sum() / 1000,
            _vtp=(pl.col("vtp_kWh") > 0).any(),
        )
        .sort("mpan", "settlementdate")
    )
    # "Normal" = the clean weeks just before the anomaly (no VTP activity), per MPAN.
    _base_start = ANOMALY_START - timedelta(weeks=PROFILE_WEEKS)
    error_threshold = (
        daily_error.filter(
            pl.col("settlementdate").is_between(_base_start, ANOMALY_START, closed="left")
            & ~pl.col("_vtp")
        )
        .group_by("mpan")
        .agg(
            baseline_median_MWh=pl.col("abs_err_MWh").median(),
            threshold_MWh=pl.col("abs_err_MWh").quantile(RECOVERY_QUANTILE),
        )
    )
    daily_error = daily_error.drop("_vtp").join(error_threshold, on="mpan", how="left")

    # Supporting view: the actual dip in the turn-down half-hours against the dip in our forecast.
    daily_learning = (
        hh_g.filter((pl.col("settlementdate") >= VTP_START) & (pl.col("vtp_kWh") > 0))
        .group_by("mpan", "settlementdate")
        .agg(
            actual_dip_MWh=pl.col("vtp_kWh").sum() / 1000,
            fc_dip_MWh=(pl.col("counterfactual") - pl.col("fc_kWh")).sum() / 1000,
        )
        .sort("mpan", "settlementdate")
    )

    def _first_run(rows, start, end):
        """First day of the first run of CATCHUP_RUN_DAYS consecutive days back at normal error."""
        _run, _run_start, _prev = 0, None, None
        for _d, _ok in rows:
            if not (start <= _d < end):
                continue
            if _ok:
                if _run > 0 and _d == _prev + timedelta(days=1):
                    _run += 1
                else:
                    _run, _run_start = 1, _d
            else:
                _run = 0
            _prev = _d
            if _run >= CATCHUP_RUN_DAYS:
                return _run_start
        return None

    _found = {}
    for _m in mpans:
        _rows = (
            daily_error.filter(pl.col("mpan") == _m)
            .select("settlementdate", pl.col("abs_err_MWh") <= pl.col("threshold_MWh"))
            .rows()
        )
        _found[_m] = {
            "adapted": _first_run(_rows, VTP_START, CLOCK_CHANGE),
            "readapted": _first_run(_rows, CLOCK_CHANGE, date(9999, 12, 31)),
        }

    _used = {_m: dict(_v) for _m, _v in _found.items()}
    _source = {_m: "detected" for _m in mpans}
    for _key in ("adapted", "readapted"):
        _ds = [_found[_m][_key] for _m in mpans]
        if len(_ds) > 1 and all(_ds) and (max(_ds) - min(_ds)).days <= SHARE_PHASES_WITHIN_DAYS:
            for _m in mpans:
                _used[_m][_key] = max(_ds)
                if max(_ds) != min(_ds):
                    _source[_m] = "detected, shared (later date)"
    for _m in mpans:
        _ov = {**CATCHUP_OVERRIDES.get("*", {}), **CATCHUP_OVERRIDES.get(_m, {})}
        if _ov:
            _used[_m].update(_ov)
            _source[_m] = "override"

    catchup = pl.DataFrame(
        [
            {
                "mpan": _m,
                "adapted_detected": _found[_m]["adapted"],
                "adapted_used": _used[_m]["adapted"],
                "readapted_detected": _found[_m]["readapted"],
                "readapted_used": _used[_m]["readapted"],
                "source": _source[_m],
            }
            for _m in mpans
        ],
        schema={
            "mpan": pl.String, "adapted_detected": pl.Date, "adapted_used": pl.Date,
            "readapted_detected": pl.Date, "readapted_used": pl.Date, "source": pl.String,
        },
    )
    return catchup, daily_error, daily_learning, error_threshold


@app.cell
def _(
    ANOMALY_END,
    ANOMALY_START,
    BASELINE_START,
    CLOCK_CHANGE,
    VTP_START,
    catchup,
    date,
    hh_g,
    pl,
):
    # ── Phases per MPAN and day ───────────────────────────────────────────────────
    PHASES = [
        "Before analysis",
        "Baseline",
        "Early VTP (excluded)",
        "Anomaly (excluded)",
        "Gap (excluded)",
        "VTP – forecast learning",
        "VTP – forecast adapted",
        "Clock change – re-learning",
        "Clock change – re-adapted",
    ]
    ANALYSIS_PHASES = [
        "Baseline",
        "VTP – forecast learning",
        "VTP – forecast adapted",
        "Clock change – re-learning",
        "Clock change – re-adapted",
    ]
    _cu = catchup.select(
        "mpan",
        _adapted=pl.col("adapted_used").fill_null(CLOCK_CHANGE),
        _readapted=pl.col("readapted_used").fill_null(date(9999, 12, 31)),
    )
    _days = hh_g.group_by("mpan", "settlementdate").agg(_early=(pl.col("vtp_kWh") > 0).any())
    _d = pl.col("settlementdate")
    day_phase = (
        _days.join(_cu, on="mpan", how="left")
        .with_columns(
            phase=pl.when(_d < BASELINE_START).then(pl.lit("Before analysis"))
            .when(_d.is_between(ANOMALY_START, ANOMALY_END)).then(pl.lit("Anomaly (excluded)"))
            .when((_d < VTP_START) & pl.col("_early")).then(pl.lit("Early VTP (excluded)"))
            .when(_d < ANOMALY_START).then(pl.lit("Baseline"))
            .when(_d < VTP_START).then(pl.lit("Gap (excluded)"))
            .when(_d < pl.col("_adapted")).then(pl.lit("VTP – forecast learning"))
            .when(_d < CLOCK_CHANGE).then(pl.lit("VTP – forecast adapted"))
            .when(_d < pl.col("_readapted")).then(pl.lit("Clock change – re-learning"))
            .otherwise(pl.lit("Clock change – re-adapted"))
            .cast(pl.Enum(PHASES))
        )
        .select("mpan", "settlementdate", "phase")
        .sort("mpan", "settlementdate")
    )
    hh_p = hh_g.join(day_phase, on=["mpan", "settlementdate"], how="left")

    # contiguous runs of each phase, for shading the timelines
    phase_spans = (
        day_phase.with_columns(_run=pl.col("phase").rle_id().over("mpan"))
        .group_by("mpan", "_run", "phase")
        .agg(start=_d.min(), end=_d.max())
        .drop("_run")
        .sort("mpan", "start")
    )
    return ANALYSIS_PHASES, PHASES, hh_p, phase_spans


@app.cell
def _(COLORS, phase_spans, pl, timedelta):
    _fill = {
        "Anomaly (excluded)": "rgba(0,0,0,0.09)",
        "Gap (excluded)": "rgba(0,0,0,0.09)",
        "Early VTP (excluded)": "rgba(0,0,0,0.09)",
        "VTP – forecast learning": "rgba(236,70,71,0.10)",
        "Clock change – re-learning": "rgba(236,70,71,0.10)",
    }
    _label = {
        "Anomaly (excluded)": "Excluded",
        "VTP – forecast learning": "Learning",
        "Clock change – re-learning": "Re-learning",
    }

    def shade_phases(fig, mpan, row, labels=False, start=None):
        for _s in phase_spans.filter(pl.col("mpan") == mpan).iter_rows(named=True):
            _ph = str(_s["phase"])
            if _ph not in _fill or (start is not None and _s["end"] < start):
                continue
            if start is not None and _s["start"] < start:
                _s = {**_s, "start": start}
            _kw = {}
            if labels and _ph in _label and (_s["end"] - _s["start"]).days >= 3:
                _kw = dict(
                    annotation_text=_label[_ph], annotation_position="top left",
                    annotation_font=dict(size=11, color=COLORS["ink2"]),
                )
            fig.add_vrect(
                x0=_s["start"].isoformat(),
                x1=(_s["end"] + timedelta(days=1)).isoformat(),
                fillcolor=_fill[_ph], line_width=0, layer="below", row=row, col=1, **_kw,
            )

    return (shade_phases,)


@app.cell
def _(ANALYSIS_PHASES, hh_p, pl):
    # ── Daily totals and the per-phase headline table ─────────────────────────────
    _aggs = dict(
        vtp_MWh=pl.col("vtp_kWh").sum() / 1000,
        fc_err_MWh=pl.col("fc_err").sum() / 1000,
        fc_err_abs_MWh=pl.col("fc_err").abs().sum() / 1000,
        settled_MWh=pl.col("settled_imb").sum() / 1000,
        settled_abs_MWh=pl.col("settled_imb").abs().sum() / 1000,
    )
    daily = hh_p.group_by("mpan", "settlementdate", "phase").agg(**_aggs).sort("mpan", "settlementdate")
    _in = pl.col("phase").cast(pl.String).is_in(ANALYSIS_PHASES)
    headline = (
        daily.filter(_in)
        .group_by("mpan", "phase")
        .agg(
            days=pl.len(),
            first=pl.col("settlementdate").min(),
            last=pl.col("settlementdate").max(),
            *[pl.col(c).mean() for c in _aggs],
        )
        .sort("mpan", "phase")
    )
    _ndays = headline.select("mpan", "phase", "days")
    breakdown = (
        hh_p.filter(_in)
        .group_by("mpan", "phase", "group")
        .agg(
            fc_err_MWh=pl.col("fc_err").sum() / 1000,
            settled_MWh=pl.col("settled_imb").sum() / 1000,
        )
        .join(_ndays, on=["mpan", "phase"])
        .with_columns(pl.col("fc_err_MWh", "settled_MWh") / pl.col("days"))
        .with_columns(pl.col("phase").cast(pl.String))
        .drop("days")
    )
    return breakdown, daily, headline


@app.cell
def _(FETCH_PRICES, PRICE_CACHE, concurrent, date, hh, json, pl, timedelta, urllib):
    # ── Elexon system prices and market index prices (cached) ─────────────────────
    _BASE = "https://data.elexon.co.uk/bmrs/api/v1"

    def _get(url, tries=3):
        _err = None
        for _ in range(tries):
            try:
                _req = urllib.request.Request(url, headers={"User-Agent": "vtp-analysis-notebook"})
                with urllib.request.urlopen(_req, timeout=30) as r:
                    return json.loads(r.read())["data"]
            except Exception as e:  # noqa: BLE001
                _err = e
        raise _err

    def _ssp(d):
        _rows = _get(f"{_BASE}/balancing/settlement/system-prices/{d.isoformat()}?format=json")
        return [(d, int(r["settlementPeriod"]), float(r["systemSellPrice"])) for r in _rows]

    def _mid(d0):
        _url = (
            f"{_BASE}/balancing/pricing/market-index?from={d0.isoformat()}T00:00Z"
            f"&to={(d0 + timedelta(days=6)).isoformat()}T23:30Z&dataProviders=APXMIDP&format=json"
        )
        return [
            (date.fromisoformat(r["settlementDate"]), int(r["settlementPeriod"]),
             float(r["price"]) if float(r["volume"] or 0) > 0 else None)
            for r in _get(_url)
        ]

    prices, price_note = None, ""
    if not FETCH_PRICES:
        price_note = "Price fetch is switched off (FETCH_PRICES = False)."
    else:
        try:
            try:  # use the operating system's certificate store if available (corporate proxies)
                import truststore

                truststore.inject_into_ssl()
            except ImportError:
                pass
            _dates = sorted(hh["settlementdate"].unique().to_list())
            _cache = pl.read_parquet(PRICE_CACHE) if PRICE_CACHE.exists() else None
            _have = set()
            if _cache is not None:
                _have = set(
                    _cache.group_by("settlementdate").agg(n=pl.col("ssp").is_not_null().sum())
                    .filter(pl.col("n") >= 46)["settlementdate"].to_list()
                )
            _need = [d for d in _dates if d not in _have]
            _new = None
            if _need:
                with concurrent.futures.ThreadPoolExecutor(8) as _ex:
                    _ssp_rows = [r for rows in _ex.map(_ssp, _need) for r in rows]
                    _starts = []
                    _d0 = min(_need) - timedelta(days=1)
                    while _d0 <= max(_need) + timedelta(days=1):
                        _starts.append(_d0)
                        _d0 += timedelta(days=7)
                    _mid_rows = [r for rows in _ex.map(_mid, _starts) for r in rows]
                _s = pl.DataFrame(
                    _ssp_rows, schema={"settlementdate": pl.Date, "settlementperiod": pl.Int16, "ssp": pl.Float64},
                    orient="row",
                ).unique(["settlementdate", "settlementperiod"])
                _mi = pl.DataFrame(
                    _mid_rows, schema={"settlementdate": pl.Date, "settlementperiod": pl.Int16, "mid": pl.Float64},
                    orient="row",
                ).unique(["settlementdate", "settlementperiod"])
                _new = _s.join(_mi, on=["settlementdate", "settlementperiod"], how="left")
            _parts = [p for p in (_cache, _new) if p is not None]
            prices = pl.concat(_parts).unique(["settlementdate", "settlementperiod"], keep="last")
            prices.write_parquet(PRICE_CACHE)
            _cov = prices.filter(pl.col("settlementdate").is_in(_dates))
            price_note = (
                f"Prices: {_cov['ssp'].is_not_null().sum():,} half-hours of System Sell Price and "
                f"{_cov['mid'].is_not_null().sum():,} of Market Index Price from Elexon "
                f"(cached in `{PRICE_CACHE}`)."
            )
        except Exception as e:  # noqa: BLE001
            prices = None
            price_note = f"Could not fetch prices from Elexon ({type(e).__name__}: {e})."
    return price_note, prices


@app.cell
def _(ANALYSIS_PHASES, hh_p, pl, prices):
    # ── £ per half-hour, per day and per phase ─────────────────────────────────────
    if prices is None:
        money_daily, money_table = None, None
    else:
        _m = hh_p.join(prices, on=["settlementdate", "settlementperiod"], how="left").with_columns(
            settled_cash_gbp=pl.col("settled_imb") / 1000 * pl.col("ssp"),
            settled_vs_mkt_gbp=pl.col("settled_imb") / 1000 * (pl.col("ssp") - pl.col("mid")),
            fc_err_cash_gbp=pl.col("fc_err") / 1000 * pl.col("ssp"),
            fc_err_vs_mkt_gbp=pl.col("fc_err") / 1000 * (pl.col("ssp") - pl.col("mid")),
        )
        _cols = ["settled_cash_gbp", "settled_vs_mkt_gbp", "fc_err_cash_gbp", "fc_err_vs_mkt_gbp"]
        money_daily = (
            _m.group_by("mpan", "settlementdate", "phase")
            .agg(pl.col(_cols).sum())
            .sort("mpan", "settlementdate")
        )
        money_table = (
            money_daily.filter(pl.col("phase").cast(pl.String).is_in(ANALYSIS_PHASES))
            .group_by("mpan", "phase")
            .agg(days=pl.len(), *[pl.col(c).mean() for c in _cols], settled_vs_mkt_total_gbp=pl.col("settled_vs_mkt_gbp").sum())
            .sort("mpan", "phase")
        )
    return money_daily, money_table


if __name__ == "__main__":
    app.run()
