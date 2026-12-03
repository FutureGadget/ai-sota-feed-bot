# RELIABILITY.md

## Reliability goals
- Daily digest workflow success rate >= 99%
- Graceful degradation when a source fails

## Operational checks
- Monitor workflow runs daily
- Keep ingest and publish steps independently retryable
- Track per-source success/failure and stale-source risk via `data/health/source_health.json`
- Use circuit breaker state (`data/health/circuit_breaker.json`) to suppress repeatedly failing sources during cooldown
- Emit low-noise degradation alerts (`data/health/latest_alerts.json`) for state transitions and prolonged instability
- Email the owner (`EMAIL_TEST_TO`) when a source's runs succeed but return 0 items for 3+ days (14+ days for `x_watch` accounts), or when the x-watch routine has saved no posts for 2 UTC days, with a weekly reminder while it lasts (`pipeline/source_alerts.py`, state in `data/health/alerts_state.json` → `zero_yield`)
