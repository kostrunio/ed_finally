import { test, expect } from "@playwright/test";
import { closeAllPositions, openApp } from "./helpers";

test.afterEach(async ({ request }) => closeAllPositions(request));

test.beforeEach(async ({ request }) => {
  await request.post("/api/portfolio/trade", { data: { ticker: "MSFT", quantity: 1, side: "buy" } });
});

test("heatmap tile is colored by P&L", async ({ page }) => {
  await openApp(page);
  const tile = page.getByTestId("heatmap-tile-MSFT");
  await expect(tile).toHaveAttribute("data-pnl", /^(up|down)$/);
  const fill = await tile.locator("rect").getAttribute("fill");
  expect(fill).toBeTruthy();
});

test("P&L chart has snapshot data points", async ({ page }) => {
  await openApp(page);
  const history = await (await page.request.get("/api/portfolio/history")).json();
  expect(history.length).toBeGreaterThan(0);
  const points = Number(await page.getByTestId("pnl-chart").getAttribute("data-points"));
  expect(points).toBeGreaterThan(0);
});

test("clicking a watchlist row selects it for the main chart", async ({ page }) => {
  await openApp(page);
  await page.getByTestId("watchlist-row-GOOGL").click();
  await expect(page.getByTestId("trade-ticker")).toHaveValue("GOOGL");
  await expect(page.getByTestId("main-chart").locator("svg").first()).toBeVisible({ timeout: 10_000 });
});
