# FinAlly E2E tests

Playwright tests (chromium) run against the app container on `http://localhost:8000` with the mock LLM.

## Run

From the project root:

```bash
docker build -t finally .
docker volume rm finally-e2e-data 2>/dev/null
docker run -d --name finally-e2e -p 8000:8000 --env-file .env -e LLM_MOCK=true -v finally-e2e-data:/app/db finally

cd test
npm install
npx playwright install chromium
npx playwright test
```

Clean up:

```bash
docker rm -f finally-e2e && docker volume rm finally-e2e-data
```

## Notes

- Use a fresh volume per run: `01-fresh-start.spec.ts` asserts the seeded state ($10,000 cash, no positions).
- The other specs use relative assertions and tolerate leftover state and live prices.
- Tests run serially (`workers: 1`) because they share one database.
- Override the target with `BASE_URL=http://host:port npx playwright test`.
- Report: `npx playwright show-report`.
