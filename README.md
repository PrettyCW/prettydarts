# PrettyDarts v0.1.0 — Foundation

Canonical URL: https://prettyuwu.com/prettydarts (not provisioned yet).
See DESIGN_CANON.md and IMPLEMENTATION_PLAN.md.

```sh
pip install -r requirements-dev.txt
python -m pytest -q
PRETTYDARTS_SECURE_COOKIES=0 uvicorn app:app --reload
```
Open http://localhost:8000/prettydarts/. Disable secure cookies ONLY on local HTTP.
Configure PRETTYDARTS_DB, PRETTYDARTS_BASE_PATH (default /prettydarts; empty for standalone root), PRETTYDARTS_SECURE_COOKIES (default 1). Railway requires a persistent volume at /data. Health: /health or /prettydarts/health. Reverse proxy must forward the prefix intact; no production changes authorized. Path-specific cookies reduce accidental collision but same-origin apps are not security-isolated. Use trusted sibling applications. Auth throttling uses server-observed IP; verify trusted proxy handling in QA. Accounts are private by default. Live scoring, history, statistics and public profiles are not implemented yet. Docker build runs the regression suite before producing an image.
