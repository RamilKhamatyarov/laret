# Documentation delivery evidence

## Phase 1: baseline (before edits)

- `./gradlew shadowJar --offline` and the resulting JDK 25 fat JAR's
  `doc generate --format md --lang all --output-dir build/tmp/docs-audit`
  produced 189 files: 63 command pages, 30 group indexes and a landing page
  per locale, plus one configuration. Only `file/create.md` exists as authored
  command prose in either locale. The generator emits literal See Also IDs.
- The root MkDocs configuration had no site URL, navigation, branding or
  source links. It explicitly excluded the command generator's configuration.
  The docs workflow already enables native access for Jansi and checks the
  launcher for warnings; those protections do not need replacement.
- Live HTTP checks on 2026-12-01: the Pages home returned 200; `/laret/benchmarks/`,
  `/laret/docs/benchmarks.md` and `/laret/managed-sidecar-manifest/` returned
  404. The public sitemap returned XML containing `<loc>None./</loc>` and
  `hreflang="es" href="Nonees/"`. These are pre-change observations.
- Source checks confirm the advisory strict step, three uncached tapes, 24
  opening feature bullets, malformed opening emphasis, and a release matrix
  without Intel macOS. No tracked raw results JSON or project contribution,
  changelog, security or issue/PR template was found. These later phases have
  not been accepted by this audit.

## Phase 1: local acceptance

- The publication workflow passes `--site-template docs/website/mkdocs.yml.in`
  and builds the resulting `build/docs-site/mkdocs.yml`. The untemplated
  library path still produces its original files; no second publication
  configuration is maintained.
- `./gradlew test --tests 'io.github.laretframework.doc.*' shadowJar ktlintCheck --offline`
  passed. `DocGenerateCommandTest` covers the optional template, quoted YAML
  keys, a path containing spaces, and a single effective config outside the content.
- Built both locales with MkDocs 1.6.1, Material 9.7.6 and static-i18n 1.3.1.
  For the smoke build only, copy `src/test/resources/website/formatting.md` to
  the generated `docs/en/` before invoking MkDocs. The fixture is not deployed.
  `python docs/website/check_site.py build/docs-site/public` verified 194 pages
  in that build, including locale alternates, canonical URLs and edit targets.
- `node docs/website/check_browser.cjs build/docs-site/public build/docs-site/screenshots`
  passed using local Playwright Chromium (optional fourth argument: module path).
  It serves the local output at the Pages URL in the browser, including real
  404 responses. Verified collapsed reference groups, theme changes by keyboard
  persisted across reload, linked tabs, a rendered Mermaid diagram, and recovery
  from unknown nested English and Spanish URLs. Screenshots: `desktop-reference.png`,
  `mobile-reference.png`, and `{desktop,mobile}-{en,es}-404.png`.
- Live URLs above were checked **before** changes. No deployment was performed.

## Phase 2: initial publication checks

- The MkDocs publication hook copies the existing English benchmark report
  and managed manifest without altering their contents. SHA-256 of each
  assembled input matches its repository original. Their edit links point to
  those originals. The manifest still says that managed installation and
  launch through the CLI are unavailable.
- `python -m unittest discover -s docs/website -v`: four link-mapping tests
  passed (reference links, nested badge, sources, assets, fragments and code).
  The README keeps repository-relative destinations on GitHub. Its generated
  landing page links to the assembled docs and to the actual repository license.
- `python -m mkdocs build --strict -f build/docs-site/mkdocs.yml -d public`
  passed. `python docs/website/check_site.py build/docs-site/public` verified
  the 196-page smoke build including both locales of the formatting fixture,
  actual HTML tables, the manifest qualification and its archive-section anchor.
  Desktop and mobile Chromium checks passed again. MkDocs strictness here is
  not the command-prose coverage gate scheduled for Phase 4.
- The committed report identifies the 2026-11-22 AMD run at `bf3ce3bc`.
  The available local ZIP instead contains the 2026-11-26 Intel run at
  `81ddfb73` (archive SHA-256
  `3da39b3c4c016071f39354ea4be00a789b6ac20eec5320d23b18ff685f6052e0`).
  At this checkpoint no raw JSON was tracked and the two runs were not mixed.

## Phase 2: approved chart source and verification

- The selected source is the November 22 AMD run, not the November 26 Intel
  run. GitHub's artifact API reported run `45016473990`, artifact
  `14752565633` and ZIP SHA-256 `5f08f776b82050e08209b6e2cb9f14094a793c0487629e43a398c95fc62ff03e`.
  The retrieved ZIP and the user's downloaded copy both matched.
  All 74 Markdown table lines matched the repository report. The archival
  JSON is preserved under `benchmarks/results/2026-11-22/` with its original
  bytes and a checksum test. No network request is needed to build the chart.
- The harness renderer's `--fanout-chart` option generates an SVG and a
  text-equivalent table for the five default-jobs, 10,000-task records. The
  benchmark page publishes both plus a downloadable copy of the exact JSON.
  Whole-process wall time is not presented as an isolated cold-start measure.
- `python -m unittest discover benchmarks/harness`: 30 passed, including
  raw digest, unrounded values, proportional bar lengths, deterministic target
  order and rejection of duplicate/failed rows. The five publication tests
  passed (`python -m unittest discover -s docs/website`).
- Strict MkDocs build and `check_site.py` passed on the 196-page local fixture
  build. The check covered internal destinations, anchors, chart axes,
  numeric labels, equivalent table and raw download. The three published
  GIFs were fetched to the disposable build directory to verify their links;
  they were not re-rendered. Chromium checked chart decoding and viewport fit
  in both sizes (`desktop-fanout.png`, `mobile-fanout.png` under the screenshot
  directory above). This is local proof, not a deployment.
- **Approved correction:** Recomputing `target_metrics` and `versus` on the
  pinned JSON gave nine rows ahead of picocli and one level; native-to-Cobra
  peak-RSS ratios rounded to 5.2, 7.5, 5.5 and 5.6. The README now reports
  those results for this run and distinguishes them from isolated cold startup.
- Regenerated the English landing page with `doc index`, reran the strict
  MkDocs build and `check_site.py` (196 pages), and checked the resulting HTML
  for the approved summary and absence of the old blanket claim. Local Phase 2
  checks passed. Nothing was deployed.
