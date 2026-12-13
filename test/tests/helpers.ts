import { expect, type APIRequestContext, type Page } from "@playwright/test";

/** Parse a displayed money/number string like "$10,000.00" into a number. */
export function parseNumber(text: string | null): number {
  return Number((text ?? "").replace(/[^0-9.-]/g, ""));
}

/** Read the cash balance shown in the header. */
export async function readCash(page: Page): Promise<number> {
  return parseNumber(await page.getByTestId("cash-balance").textContent());
}

/** Open the app and wait until prices are streaming. */
export async function openApp(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
}

/** Place a market order through the trade bar. */
export async function trade(page: Page, ticker: string, quantity: number, side: "buy" | "sell") {
  await page.getByTestId("trade-ticker").fill(ticker);
  await page.getByTestId("trade-quantity").fill(String(quantity));
  await page.getByTestId(`${side}-button`).click();
}

/** Held quantity of a ticker according to the API (0 if no position). */
export async function heldQuantity(request: APIRequestContext, ticker: string): Promise<number> {
  const portfolio = await (await request.get("/api/portfolio")).json();
  const position = portfolio.positions.find((p: { ticker: string }) => p.ticker === ticker);
  return position ? position.quantity : 0;
}

/** Sell every open position via the API so tests do not drain cash across runs. */
export async function closeAllPositions(request: APIRequestContext): Promise<void> {
  const portfolio = await (await request.get("/api/portfolio")).json();
  for (const p of portfolio.positions) {
    await request.post("/api/portfolio/trade", { data: { ticker: p.ticker, quantity: p.quantity, side: "sell" } });
  }
}
