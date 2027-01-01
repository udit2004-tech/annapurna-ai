# Contributing to Annapurna AI

Thanks for helping improve Annapurna AI. Please keep contributions small, honest and safe.

## Tests

The test suite is four standalone scripts, run individually (each must exit 0):

```bash
.venv/bin/python test_app.py          # 85 checks
.venv/bin/python test_pro.py          # 42 checks
.venv/bin/python test_v4.py           # 44 checks
.venv/bin/python test_p0_security.py  # 30 checks
```

201 checks in total. Run all four before opening a pull request, and add or update tests for any behaviour you change.

## Rules

- **No secrets in commits.** Never commit passwords, API keys, tokens or `.env` files. Secrets come from the environment only (see `config.py` and `.env.example`, if present).
- **Demo passwords are never published or hardcoded.** Demo accounts, if any, are created locally by the maintainer and are never written into code, tests, docs or commit messages.
- **No invented claims.** Do not add unverified statistics, partnerships, testimonials or claims of official recognition.
- **Every button must work.** Do not add decorative controls, dummy links or misleading success messages.
- Keep changes focused: one concern per pull request, with a short description of what changed and why.
