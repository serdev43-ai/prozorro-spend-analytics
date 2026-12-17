# ADR-0012: Dashboard on open-source Evidence 40.1.8 (static build), pinned

- Status: accepted
- Date: 2026-12-14

## Context

The plan was an Evidence.dev project built to static files and served from GitHub Pages. What we
found on 2026-12-14:

- `evidence-dev/template` on `main` (commit 5ddd88d, 2026-08-20, "update template for Evidence
  core") is now an **Evidence Studio** project. In its `package.json`, every script (`dev`,
  `build`, `sources`) only prints that it is deprecated. The README points to a new CLI installed with
  `curl … | sh`, uses Markdoc syntax (`{% table … /%}`) and ClickHouse SQL, and recommends
  `evidence login` (an account). Self-hosting runs `evidence serve`, a long-running server with
  telemetry heartbeats, per docs.evidence.studio/cli.
- docs.evidence.dev did not load through our fetch tool (certificate error); curl reached it.
- npm still serves the open-source framework: `@evidence-dev/evidence` **40.1.8**, published
  2026-02-06, not marked deprecated; engines `node >= 18`.
- A plain `npm install` of 40.1.8 today fails (`ERESOLVE`): TypeScript 7 now satisfies an open
  peer range and conflicts with `svelte-preprocess@5.1.3`.
- The template's last pre-Studio release (commit 4b13d42, 2026-02-06) ships a `package-lock.json`.
  With it, `npm ci` installs 1 311 packages cleanly.

## Decision

- Use the open-source Evidence 40.1.8, pinned **through the template's own lockfile** from commit
  4b13d42. `npm ci` only, never `npm install` (in CI, the Makefile and the docs).
- Source: one DuckDB source (`:memory:`) reading `dashboard/data/*.parquet`, the output of
  `psa export-marts`. Paths resolve relative to `dashboard/` (checked: `data/x.parquet` works,
  `../../data/x.parquet` does not).
- Static build with `deployment.basePath` added in CI from the repository name, deployed with
  `actions/deploy-pages`. Checked on 2026-12-17 after the first Pages run failed: with a base path
  the site is still written to `build/` (not `build/<base>`), and only the links inside carry the
  prefix. Evidence prefixes absolute Markdown links (`/pipeline-health`) itself; a relative link
  (`../pipeline-health`) is resolved by the prerender crawler against `/<base>/about` and fails
  `build:strict` with "does not begin with `base`". Page links are therefore absolute.
- Telemetry off: `SEND_ANONYMOUS_USAGE_STATS=no` (read from `@evidence-dev/telemetry`).

## Alternatives

- **Evidence Studio CLI**: rejected for now. It needs a remote install script, prefers an account,
  and self-hosts as a server, while the goal is a $0 static site with no account.
- **Observable Framework 1.13.4** (static, DuckDB/Parquet friendly, last release 2026-03-02): the
  fallback if the pinned Evidence stops building. Pages are Markdown with JS, so the SQL
  and page structure here would port with moderate effort.

## Consequences

- The dashboard uses a framework that is no longer developed. Pinned and lockfile-installed, it is
  reproducible, but it gets no fixes. Dependabot alerts on its tree are expected; they affect the
  build machine only, since the output is static HTML and JS.
- The data in the public site is exactly the committed Parquet: refreshing the site means
  re-running `psa export-marts` and committing `dashboard/data/`.
