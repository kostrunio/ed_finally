import { test, expect } from "@playwright/test";
import { openApp } from "./helpers";

const TICKER = "PYPL";

test("add and remove a watchlist ticker", async ({ page }) => {
  await page.request.delete(`/api/watchlist/${TICKER}`);
  await openApp(page);
  await expect(page.getByTestId(`watchlist-row-${TICKER}`)).toHaveCount(0);

  await page.getByTestId("add-ticker-input").fill(TICKER);
  await page.getByTestId("add-ticker-button").click();
  await expect(page.getByTestId(`watchlist-row-${TICKER}`)).toBeVisible();
  await expect(page.getByTestId(`price-${TICKER}`)).toContainText(/\d/);

  await page.getByTestId(`remove-ticker-${TICKER}`).click();
  await expect(page.getByTestId(`watchlist-row-${TICKER}`)).toHaveCount(0);
});
