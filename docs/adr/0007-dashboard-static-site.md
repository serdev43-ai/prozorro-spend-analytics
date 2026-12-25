# ADR-0007: Dashboard as a static site on GitHub Pages

- Status: accepted (the framework version is ADR-0012)
- Date: 2026-12-14
- Deciders: Serhii Antoniuk

## Context and problem statement

The dashboard must be public, free, always available to a reviewer, and must not expose personal
data or warehouse credentials.

## Considered options

1. Streamlit Community Cloud: a Python app that queries the warehouse at view time.
2. Evidence: SQL in Markdown, built into a static site and hosted on GitHub Pages.
3. Looker Studio on BigQuery.

## Decision outcome

Chosen option: "Evidence static site on GitHub Pages", because a static site never sleeps, needs
no runtime secrets, keeps every page and query in version control, and costs nothing.

- Data: the site is built from a committed Parquet export of aggregate and ops marts
  (`psa export-marts`, under 1 MB on 2026-12-14). The export refuses facts, empty tables, anything
  over 20 MB and any text that looks like a personal id (docs/privacy.md, runbook I7).
- Build: `.github/workflows/dashboard.yml` builds in strict mode and deploys to Pages.
- Planned, not built: building from BigQuery marts in CI. BigQuery prod runs since 2026-12-20 and
  its marts match DuckDB (README, "Prod on BigQuery"), but the committed Parquet stays the only
  dashboard source: Pages needs no credentials, and the numbers are the same.

### Consequences

- Good: a reviewer opens a link; nothing can be queried beyond the exported aggregates.
- Good: the dashboard data changes only through a commit, so every refresh has a diff.
- Bad: no ad-hoc filtering beyond what the pages offer. Freshness depends on someone running
  the export (or a scheduled CI job once BigQuery is live).
- Streamlit: rejected because Community Cloud apps sleep when idle and the app needs secrets at
  runtime. Looker Studio: rejected because it is not version-controlled and needs a Google sign-in
  to edit.
