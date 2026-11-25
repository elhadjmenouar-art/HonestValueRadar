# System Architecture & Quality Rules (Private)

1. **Privacy & Security:** Never hardcode API keys, tokens, or secrets in code or JSON files. Always read secrets from environment variables (`os.getenv`).
2. **Modular Isolation:** Every external API source must have its own file inside `stage1_fetch/` wrapped in `try/except` with explicit timeouts. Failure of one API must NEVER crash the pipeline.
3. **Strict Data Validation:** Every fetched coupon, deal, or freebie must pass through `stage2_brain/` Pydantic schemas. Drop any item with missing URLs, expired dates, or banned keywords (gambling, alcohol, adult, dating, fake loans).
4. **Zero-Downtime Guard:** Before deploying to Cloudflare Pages, run `pytest` in `stage4_tests/`. If any test fails or total generated valid pages drop below minimum threshold, abort deployment immediately to preserve the last healthy build.
5. **Clean UX:** Strictly no pop-ups, no pop-unders, no misleading buttons. Static clean banners only.
6. **Zero-Cost Stack:** Rely strictly on Python standard libraries + lightweight packages (`requests`, `pydantic`, `pytest`), Hugo static generator, GitHub Actions, and Cloudflare Pages.
