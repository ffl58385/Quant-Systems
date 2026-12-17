# AXIOM V26.0 — commercial foundation / private beta

This is not a production launch. The V21 research engines and shared-secret access gates are preserved byte-for-byte. The new customer workspace is separate and does not grant access to the legacy research tools. Customer watchlists and feedback persist in the API database; trading accounts remain session-based. No payment collection, live execution, or commercial market-data rights are provided.

## Existing Streamlit deployment
Back up the repository and trading JSON accounts. Replace app.py, auth.py, quant_terminal.py, market_maker.py, requirements.txt, and add customer.py. Keep existing Streamlit secrets and theme. The legacy workspaces remain usable; customer accounts require a separately running API configured through AXIOM_API_URL (environment variable). Do not expose the API publicly without TLS, rate limiting, and a security review.

## Local full-stack beta
Install Docker and Compose. Copy .env.example to .env and set unique random values (DB_PASSWORD should be URL-safe). Run `docker compose up --build` and open http://localhost:8501. The legacy shared-secret workspaces require existing Streamlit secrets; to enable them locally mount your private secrets.toml into the web container at /app/.streamlit/secrets.toml read-only. Never commit secrets. API is internal to Compose; database volume persists. Customer accounts are invite-only. Use a test email and a unique password of at least 12 characters. To run without Docker: install requirements, set BETA_INVITE, start `uvicorn service:app`, then `streamlit run app.py` in another terminal. SQLite is the default for local development.

## Verification
Run `pip install pytest httpx` and `python -m pytest -q test_service.py`. Tests cover invitation enforcement, duplicate registration, bad credentials, user-specific watchlists, feedback and logout. SQLite test passed; PostgreSQL, Docker and Streamlit runtime were not tested. Existing engines unchanged, not revalidated. FastAPI startup hook emits a deprecation warning.

## Launch gates (not completed)
- Independent security review: rate limits, email verification, password reset, MFA, TLS, audit logs, retention/deletion, backups and recovery.
- Integrate customer identity and entitlements into all research and trading routes; isolate and persist trading ledgers. Move automation to supervised workers.
- Licensed data provider and contractual review before customer access to market data.
- Payment provider test integration, verified webhooks, subscription lifecycle, taxes and refunds. Pricing remains illustrative; billing disabled.
- Regulatory and legal review, privacy policy and terms, brand clearance, model validation, end-to-end tests, customer beta and operational monitoring.
- React/Next.js migration remains outstanding; Streamlit retained for compatibility.

## V30 founder preparation increment
Adds customer preferences, authenticated account data export and deletion, and attempts API session revocation on global logout. Existing research engines remain unchanged and gated separately. No commercial data or payment activation. `business/` contains formation checklist, launch gates, legal review brief, vendor inquiry, budget scenarios and beta interview script. All are working drafts, not filings or approvals. Run the same test command; two SQLite tests cover original behavior and new privacy endpoints. Deletion does not erase backups or separately exported trading data. Global logout blocks on API failure; customer workspace offers local session clearing. Production frontend, billing, worker and identity integration remain outstanding. Do not expose this build to public customers yet.
