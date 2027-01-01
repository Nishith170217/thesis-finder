# V17.7 — Cyber Valley and MCML

Enable access flags only after permission is established. MCML group pages require a separate confirmation. Research enquiries are exported separately and never notified or tracked as vacancies. Unknown vacancy locations are not inferred from employer names; such listings may be excluded by existing Germany matching. No new detail cache; existing caches unchanged. MPI-IS and DFKI deferred.

# V14.3 — FZI production integration

Run `python assistant.py` after installing the existing requirements. Copy your existing `.env` and `assistant_state.db` into the new folder while the assistant is stopped. Keep backups. Do not overwrite credentials with the example. Add `ENABLE_FZI=1` and `FZI_ACCESS_CONFIRMED=1` only if automated access is confirmed permitted; otherwise leave confirmation at 0. Telegram is optional for CSV scans.

FZI refreshes listing discovery every scan, caches parsed details for 24 hours, checks robots rules before using details, and limits retrieval to 30 pages, 300 details and a 600-second soft budget. Cache is local and excluded from distribution. No browser bypass. Coverage and actual vacancy availability remain unverified. Unknown degree eligibility is flagged, not confirmed. Advertised start is separate from availability. Explicit unpaid theses receive zero financial bonus. Five CSV fields are appended. Historical tests are excluded from the production ZIP; 90 unittest cases and the existing FZI self-test passed before packaging.

# Thesis Assistant V13.3

Current release only. Eleven configured sources: Arbeitnow, Stellenwerk, Fraunhofer, Bosch, Audi, Siemens, BMW, DLR, Infineon, FAPS and fortiss. DFKI is pending and not integrated.

## Upgrade
Stop the old assistant. Extract this archive into a new directory. Back up and copy your existing `.env` and `assistant_state.db` into it. Do not copy old Python files or caches. Python 3.10+ recommended.

    python -m pip install -r requirements.txt -r requirements-audi.txt
    python -m playwright install chromium

In `.env`, add `ENABLE_FORTISS=1` and, only if your previous authorization for automated retrieval remains valid, `FORTISS_ACCESS_CONFIRMED=1`. Without confirmation fortiss is skipped. Runtime robots checks remain mandatory; access errors stop fortiss retrieval. Other sources continue. Shell settings override `.env`.

    python assistant.py

This writes thesis_opportunities.csv. For notifications use `python assistant.py --notify --loop` with existing private Telegram settings. Do not run overlapping instances. Application tracking and database schema retained. Cloud deployment not configured.

## Validation
    python -m unittest discover -p 'test_*.py'
    python fortiss.py --self-test

Optional standalone live diagnostic, only with valid access permission: `python fortiss.py --diagnostic --access-confirmed`.

Fortiss uses listing titles provisionally when substantive listing and detail titles conflict; original titles retained in diagnostic. Payment evidence uses explicit remuneration phrases; unpaid/conflicting fortiss listings receive no financial bonus. Other scoring weights unchanged. Unknown workplace and publication dates remain unknown; availability requires confirmation. Industry evidence is retained in adapter records, not a new CSV column or ranking weight. No persistent fortiss cache; scan limited to 30 detail links. Independent access permission and complete coverage are not established. Live V13.3 scan pending.

Regression tests retain historical test filenames because they protect current functionality; no old release archives, exploratory scripts, credentials, databases, reports or caches are packaged.

## V15.3 OFFIS
OFFIS is enabled by default but makes no requests unless OFFIS_ACCESS_CONFIRMED=1 is explicitly set after permission is established. Install requirements.txt again. Four official starting pages are refreshed each scan; detail text is cached for 24 hours in .details_OFFIS_v153.json, with listing hint validation and atomic writes. Research-only advertisements are excluded from automatic recommendations. Zero eligible jobs is normal. Unknown or unverified payment receives no financial bonus. Dates and actual availability remain unconfirmed. Run python offis.py --self-test or python offis.py --diagnostic --access-confirmed (only with permission). Diagnostic runs bypass cache. Keep existing .env and assistant_state.db when migrating. Cache contains public advertisement text, not credentials; email addresses are redacted. Do not share caches. Full coverage and live eligible PDF extraction remain unverified.

## V16.3 Helmholtz Munich (production candidate)
Install `python -m pip install -r requirements.txt` and `python -m playwright install chromium`.
The German recruitment portal is the only Helmholtz listing source. Set ENABLE_HELMHOLTZ=1 and HELMHOLTZ_ACCESS_CONFIRMED=1 in .env only after confirming permission for the portal, detail host and associated BITE resources. Otherwise leave confirmation at 0. Headless browser discovery is used in production; no direct API replay. Standalone `python helmholtz.py --self-test` and `python helmholtz.py --diagnostic --access-confirmed --browser` are available. The latter requires the same permission. Cache `.details_HELMHOLTZ_v163.json` stores public detail HTML locally for up to 24 hours, with fresh listing discovery and robots checks before reuse. Do not share the cache: HTML can contain contact details or embedded metadata. Delete it to force fresh details. Expired deadlines are rechecked on every scan. CSV adds institute, application_deadline and industry_evidence. Unknown payment receives no financial bonus. Career titles are filtered locally; interactive career-level filter selection and full coverage remain unverified. Headless production live validation is pending. Preserve .env and assistant_state.db from the previous release while stopped; do not copy old Python files.

## V17.8.4 filtering correction
Validated student-alternative metadata from Cyber Valley and MCML now contributes to student classification without rewriting titles. Technical topic evidence must be corroborated by the production description for the additional technical-role route. Unknown workplace locations remain excluded; no location is inferred from university names. The main scan writes vacancy_filter_diagnostic.json with terminal filter outcomes for normalized Cyber Valley and MCML candidates. Research enquiries remain separate. Offline replay uses diagnostic topic summaries, not original vacancy descriptions. Run `python -m unittest test_v177 test_v1784 cybervalley.Tests mcml.Tests` for offline tests. Live validation is pending.
