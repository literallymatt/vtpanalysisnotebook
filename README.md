# VTP analysis notebook

A [marimo](https://marimo.io) notebook showing how a Virtual Trading Party's (VTP) demand turn-down
under P415 affects a supplier's **forecast error** and **settled imbalance**, MPAN by MPAN.

Our forecast is trained on metered consumption, so it learns the VTP's daily dip. But the supplier
is settled on metered consumption **plus** the VTP's delivered volume. The notebook shows:

- how the turn-down (and the rebound after it) changes the daily profile;
- forecast error (forecast − metered) and settled imbalance (forecast − (metered + VTP volume))
  moving in opposite directions once the forecast adapts;
- the error that comes back after a clock change, when the VTP's turn-down moves to different
  settlement periods;
- an estimate in £ using Elexon system prices and the Market Index Price.

## Run

Needs Python 3.12 or newer.

```bash
pip install -r requirements.txt
marimo edit vtp_forecast_impact.py
```

1. Build `combined_df` in the data cell at the top. It needs these columns: `mpan`, `settlementdate`,
   `settlementperiod`, `consumption` (kWh), `fc_kWh` (kWh), `dt_local`, `dt_utc`,
   `settlementruntype`, and `secondaryhhdeliveredvolumesnonlosses` (MWh, positive = turn-down).
2. Check the dates in the configuration cell (anomaly window, VTP start, clock change, and the
   thresholds used to find the catch-up dates and the rebound).
3. Run all cells.

To share a static report:

```bash
marimo export html vtp_forecast_impact.py -o vtp_report.html --no-include-code
```

The exported HTML loads marimo's viewer from a CDN, so readers need internet access.

## Data and privacy

The notebook contains no customer data. `.gitignore` excludes parquet, CSV and HTML files so
neither data extracts nor rendered reports (which contain the numbers) get committed.

System prices come from Elexon's public Insights API (`data.elexon.co.uk`) and are cached in
`elexon_prices_cache.parquet`. Set `FETCH_PRICES = False` in the configuration cell to skip that
step; the £ section is then left out.
