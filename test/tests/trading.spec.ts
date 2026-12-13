import { test, expect } from "@playwright/test";
import { closeAllPositions, heldQuantity, openApp, readCash, trade } from "./helpers";

test.afterEach(async ({ request }) => closeAllPositions(request));

test("buy shares: cash decreases and position appears", async ({ page }) => {
  await openApp(page);
  const cashBefore = await readCash(page);
  const qtyBefore = await heldQuantity(page.request, "NVDA");

  await trade(page, "NVDA", 2, "buy");

  await expect(page.getByTestId("position-row-NVDA")).toBeVisible();
  await expect.poll(() => readCash(page)).toBeLessThan(cashBefore);
  expect(await heldQuantity(page.request, "NVDA")).toBeCloseTo(qtyBefore + 2);
});

test("sell shares: cash increases, position updates then disappears", async ({ page }) => {
  await openApp(page);
  const held = await heldQuantity(page.request, "JPM");
  if (held > 0) {
    await trade(page, "JPM", held, "sell");
    await expect.poll(() => heldQuantity(page.request, "JPM")).toBe(0);
  }
  await trade(page, "JPM", 2, "buy");
  await expect(page.getByTestId("position-row-JPM")).toBeVisible();

  const cashBefore = await readCash(page);
  await trade(page, "JPM", 1, "sell");
  await expect.poll(() => readCash(page)).toBeGreaterThan(cashBefore);
  await expect.poll(() => heldQuantity(page.request, "JPM")).toBeCloseTo(1);
  await expect(page.getByTestId("position-row-JPM")).toBeVisible();

  await trade(page, "JPM", 1, "sell");
  await expect(page.getByTestId("position-row-JPM")).toHaveCount(0);
});

test("selling more than held is rejected with 400", async ({ page }) => {
  await openApp(page);
  const response = await page.request.post("/api/portfolio/trade", {
    data: { ticker: "META", quantity: 1_000_000, side: "sell" },
  });
  expect(response.status()).toBe(400);
  expect((await response.json()).detail).toBeTruthy();
});
