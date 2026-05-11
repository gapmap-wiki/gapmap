# Changelog

## [1.0.0] — 2026-05-11

First stable release.

### Added
- Scoring system with 4 metrics: Notability (N), Language Coverage (L), Vitality (V), Quality (Q)
- Support for 56 Wikipedia languages (was 42)
- Lazy loading: wiki data loaded on-demand per language pair
- Automated pipeline with cron (weekly dump download + processing)
- stats.json endpoint for frontend statistics
- run_pipeline.sh for full pipeline automation
- Frontend shows total candidates, max/avg languages per article
- "Articles only" filter to exclude disambiguation, lists, redirects
- Customizable font colors for score indicators in frontend

### Fixed
- OOM crashes resolved via lazy loading architecture (memory: 12GB+ → 2.2GB)
- Japanese (ja) wiki processing: fixed encoding/parsing issues
- Czech (cs) wiki processing: fixed dump handling
- Removed duplicate gapmap-api.service that conflicted on port 8000
- Fixed process_dump.py to handle all 56 languages correctly

### Infrastructure
- systemd service with Restart=always, RestartSec=5
- nginx reverse proxy with SSL (Let's Encrypt)
- certbot auto-renewal timer enabled
- Reboot test passed: all services recover automatically
- Cleaned up old service files and verified boot order

---

## [0.2.0] — 2026-05-10

### Added
- Reading settings from config
- Expanded from initial set to 42 wiki languages

---

## [0.1.0] — 2026-05-10

### Added
- Initial commit: GapMap pipeline + frontend prototype

