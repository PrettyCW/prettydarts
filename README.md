# PrettyDarts v0.1.0 — Release candidate

Canonical URL: https://prettyuwu.com/prettydarts (production not provisioned).
See DESIGN_CANON.md and IMPLEMENTATION_PLAN.md for rules, scope and QA evidence.

```sh
pip install -r requirements-dev.txt
python -m pytest -q tests
PRETTYDARTS_SECURE_COOKIES=0 uvicorn app:app --reload
```

Open http://localhost:8000/prettydarts/. Disable secure cookies ONLY on local HTTP.
Set PRETTYDARTS_DB, PRETTYDARTS_BASE_PATH (default /prettydarts; empty for standalone root), PRETTYDARTS_SECURE_COOKIES (default 1). Mount persistent volume at /data. Health: /health or /prettydarts/health. Reverse proxy must preserve the path prefix, HTTPS and trusted proxy handling. Path-scoped cookies reduce accidental collision but same-origin apps are not security-isolated; use trusted sibling applications.

Implemented: X01 dual input, local multiplayer, match history, audited corrections, statistics, practice, Cricket/Cutthroat, Count Up, Around the Clock, opt-in community. Self-reported scores are not independently verified. Remote play and automatic Autodarts sync deferred.

## Release validation

Docker QA stage executes backend and Chromium browser tests; runtime image excludes browser and test dependencies. Disposable Railway only: `python qa_runtime.py` is a guarded test entry point, not the production command. Production uses the Docker default Uvicorn command.

## Backup and restore

```sh
python backup_db.py /data/prettydarts.sqlite3 /secure-backups/prettydarts-YYYYMMDD.sqlite3
python backup_db.py /secure-backups/prettydarts-YYYYMMDD.sqlite3 /isolated/restore.sqlite3
```

Use new destination paths; never copy a live WAL database with a plain file copy. Verify restored data in an isolated service before a production restore. Keep encrypted/off-volume backups with access controls. The utility verifies integrity and foreign keys. It does not automatically rotate backups or replace a running database.

Production deployment and routing require explicit owner approval. No automatic production migration or deployment is authorized by the QA milestone.
