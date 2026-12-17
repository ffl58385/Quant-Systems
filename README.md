# AXIOM V31.0 — Universal Access Edition
Free access, no subscriptions or premium tiers. Controlled beta, not public launch. Existing financial engines unchanged.

## Install
Back up your repository and trading JSON files. Extract this ZIP into the repository root, retaining private Streamlit secrets. Commit the application files; keep business planning documents private if desired. Existing shared-secret access remains available. Customer accounts need a separate FastAPI service.

## Local deployment
Copy .env.example to .env; set a URL-safe DB_PASSWORD and a strong BETA_INVITE. Run docker compose up --build; open http://localhost:8501. Alternatively install requirements and run uvicorn service:app and streamlit run app.py separately. Default SQLite is for development. Never commit secrets.

## Access controls
AXIOM_OPEN_REGISTRATION=1 on API enables registration without invitations. AXIOM_FREE_RESEARCH=1 on web enables both research engines for any valid customer session, without separate passwords. Both default to 0; only enable after licensing and security review. Existing administrator passwords still work. No paid entitlement checks. Customer token validated via API on research access; unavailable API fails closed for customer access. Sign out clears local session. Trading remains session-based.

## Verification and launch gates
Run python -m pytest -q test_service.py. SQLite API tests only; Docker/PostgreSQL and Streamlit runtime not verified. No donation processor, real trading, verified company formation or licensed data included. Email verification, reset, rate limiting, compute quotas, persistent trading, privacy/legal review and security audit are required before public launch. Transparency page is a draft. Do not expose the beta publicly yet.
