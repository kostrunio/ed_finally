import { test, expect } from "@playwright/test";
import { closeAllPositions, openApp } from "./helpers";

test.afterEach(async ({ request }) => closeAllPositions(request));

async function sendChat(page: import("@playwright/test").Page, text: string) {
  await page.getByTestId("chat-input").fill(text);
  await page.getByTestId("chat-send").click();
}

test("mock chat replies to a message", async ({ page }) => {
  await openApp(page);
  const text = `hello ${Date.now()}`;
  await sendChat(page, text);
  await expect(page.locator("[data-testid=chat-message][data-role=assistant]").filter({ hasText: `Mock response: ${text}` })).toBeVisible();
});

test("mock chat buy executes a trade shown inline", async ({ page }) => {
  await openApp(page);
  const actionsBefore = await page.getByTestId("chat-action").count();
  await sendChat(page, "please buy something");
  await expect(page.locator("[data-testid=chat-message][data-role=assistant]").filter({ hasText: /Mock: buying 1 share of [A-Z.]+\./ }).last()).toBeVisible();
  await expect(page.getByTestId("chat-action")).toHaveCount(actionsBefore + 1);
  await expect(page.getByTestId("chat-action").last()).toHaveAttribute("data-status", "executed");
});
