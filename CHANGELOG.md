# Changelog

All notable changes to Annapurna AI are recorded here.

## [Unreleased] — Phase 5

- Added MIT License (`LICENSE`).
- Added GitHub Actions CI (`.github/workflows/ci.yml`) running the four test scripts on push and pull requests to `main`.
- SEC-07 fix: `docker-compose.yml` now requires a strong `SECRET_KEY` in `.env` (`${SECRET_KEY:?Set a strong SECRET_KEY in .env}`) instead of falling back to a default value; the old default value is also added to the known-defaults blocklist in `config.py` as defence in depth.
- SEC-09: `static/profile_pics/` and `uploads/` added to `.gitignore`.
- Added `SECURITY.md` (points to `SECURITY_GUIDE.md`) and `.dockerignore`.
- `vercel.json`: `*.db` added to `excludeFiles`.
- README test counts corrected to the verified per-file counts: 85 / 42 / 44 / 30 = 201 total.

## Phase 3 corrections — 2027-01-01

- Phase 3 corrections verified: 201 checks (85 + 42 + 44 + 30), up from 197 at P0.
- Pickle loading is retrain-only: stored model files are never unpickled from untrusted sources; models retrain automatically on first forecast use.

## P0 security fixes — 2027-01-01

- P0 security fixes applied and verified: 197 checks passing.
- Secrets moved to environment-only configuration; known default secret values are rejected in production.
