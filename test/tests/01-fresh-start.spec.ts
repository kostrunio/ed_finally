import { test, expect } from "@playwright/test";
import { openApp, readCash } from "./helpers";

const DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"];

test.describe("fresh start (requires a fresh DB volume)", () => {
  test("shows the default watchlist and $10,000 cash", async ({ page }) => {
    await openApp(page);
    for (const ticker of DEFAULT_TICKERS) {
      await expect(page.getByTestId(`watchlist-row-${ticker}`)).toBeVisible();
    }
    expect(await readCash(page)).toBe(10000);
    await expect(page.getByTestId("total-value")).toContainText(/\d/);
  });

  test("shows no positions in the heatmap", async ({ page }) => {
    await openApp(page);
    await expect(page.getByTestId("heatmap")).toContainText("No positions");
  });
});

test("prices are streaming", async ({ page }) => {
  await openApp(page);
  const price = page.getByTestId("price-AAPL");
  await expect(price).toContainText(/\d/);
  const first = await price.textContent();
  await expect(price).not.toHaveText(first ?? "", { timeout: 15_000 });
});

test("connection status is green while streaming", async ({ page }) => {
  await openApp(page);
  await expect(page.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
});
