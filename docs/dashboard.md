# Dashboard

Static Evidence site (ADR-0012) on the Parquet that `psa export-marts` writes to `dashboard/data/`.
Only aggregates, ops marts and lookups are exported, never facts. The export fails if any text value
contains a 10-digit number or the total passes 20 MB.

## Pages and the questions they answer

| Page | Question | Source |
|---|---|---|
| Home | How much is contracted, how competitive, how current? | `agg_buyer_spend_monthly`, `agg_noncompetitive_share_month`, `agg_competition_by_method_month`, `ops_freshness` |
| Top buyers and suppliers (Q1) | Who spends and who receives the most? Year, region and UAH/USD/EUR filters | `agg_buyer_spend_monthly`, `agg_supplier_spend_monthly` |
| Competition (Q2) | Valid bids per lot and single-bid share by procedure and CPV | `agg_competition_by_method_month` |
| Non-competitive (Q3) | Share of procedures without competition, by count and value | `agg_noncompetitive_share_month` |
| Savings (Q4) | Expected vs contracted value by procedure and CPV, same VAT basis | `agg_savings_by_method_cpv` |
| Concentration (Q5) | HHI per CPV division and year; top suppliers in a division | `agg_hhi_cpv_year`, `agg_supplier_cpv_year` |
| Regions (Q6) | Spending and competition by buyer region | `agg_region_month`, `dim_region` |
| Dependence (Q7) | Buyers whose largest supplier takes > 50 % | `agg_buyer_supplier_dependence_year` |
| Pipeline health | Freshness, runs per day, dbt test trend | `ops_freshness`, `ops_ingest_runs_daily`, `ops_dbt_test_trend` |
| About | Sources, sample, privacy, limitations | — |

## Refresh

```bash
make dbt-build TARGET=dev   # or wait for Airflow's dbt_build
make export-marts
make dashboard-build        # strict: fails on any query or page error
make dashboard-screenshots  # optional, docs/img/
make dashboard-gif          # optional, docs/img/dashboard-tour.gif
```

Commit `dashboard/data/`; the `dashboard` workflow builds and deploys the site to GitHub Pages: <https://serdev43-ai.github.io/prozorro-spend-analytics/>.
`make dashboard-dev` runs the dev server locally.

## Spot checks

`uv run python scripts/dashboard_spot_checks.py` computes three numbers that the dashboard shows
from the exported aggregates, and again directly from `marts.fct_*`.

Run on 2026-12-20 after the nightly Airflow run (data through 2026-12-19):

Export 2026-12-20T12:42:13+00:00: bronze 2026-11-14 .. 2026-12-19, 11993 versions

| Check | Dashboard (aggregate) | Direct from facts | Match |
|---|---|---|---|
| Home: contracted value, UAH (active contracts) | 4,471,638,332.4500 | 4,471,638,332.4500 | yes |
| Home: non-competitive share of tenders (excl. cancelled/unsuccessful) | 0.8313 | 0.8313 | yes |
| Concentration: HHI of the largest CPV division in the latest year | 5,421.6425 | 5,421.6425 | yes |

The home page shows the first two rounded (4,471.6M UAH, 83.1%), and the concentration heatmap
shows 5,422 for "Petroleum products, fuel, electricity and other sources of energy" in 2026.

## Screenshots

![Animated tour of seven dashboard pages](img/dashboard-tour.gif)

`make dashboard-gif` records the tour above (`scripts/dashboard_gif.py`: seven pages, a frame at the
top and one after scrolling to the charts, 960 px, 1.8 s per frame).

The first recording showed that the "Top 20 buyers" chart had been unreadable since the first
build: buyer names of 80+ characters took the whole width and squeezed the bars to nothing. The
error-text check could not see it. The chart now labels bars with the rank and the first 40
characters; the table under it keeps the full names.

Taken by `make dashboard-screenshots` from the local static build (1400 px wide, full page).

- [index](img/dashboard-index.png)
- [top-buyers-suppliers](img/dashboard-top-buyers-suppliers.png)
- [competition](img/dashboard-competition.png)
- [non-competitive](img/dashboard-non-competitive.png)
- [savings](img/dashboard-savings.png)
- [concentration](img/dashboard-concentration.png)
- [regions](img/dashboard-regions.png)
- [dependence](img/dashboard-dependence.png)
- [pipeline-health](img/dashboard-pipeline-health.png)
- [about](img/dashboard-about.png)

![Home](img/dashboard-index.png)
