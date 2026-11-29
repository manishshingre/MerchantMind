import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

async function reset(request: APIRequestContext, merchant: string) {
  const api = process.env.E2E_API_URL;
  if (!api || !process.env.E2E_DASHBOARD_URL) {
    throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
  }
  await expect(await request.post(`${api}/api/v1/demo/merchants/${merchant}/reset`, { data: { confirm: true } })).toBeOK();
}

async function confirmProfile(page: Page, merchant: string, category: string, objective: string) {
  await page.goto(`/business-profile?merchant=${merchant}`);
  await page.getByLabel("Describe what you sell or which services you offer").fill("A local shop with recorded catalogue prices.");
  await page.getByLabel("Growth objective").selectOption(objective);
  const categoryField = page.getByLabel("Category", { exact: true });
  await categoryField.selectOption(category);
  await page.getByRole("button", { name: "Confirm category" }).click();
  await expect(page.getByText("Business category confirmed.", { exact: true })).toBeVisible();
}

test("Ask Partner declines campaign actions and the scorecard explains gaps", async ({ page, request }) => {
  await reset(request, "dairy-sparse");
  await page.goto("/today?merchant=dairy-sparse&tab=partner");
  const question = page.getByRole("textbox");
  await question.fill("Approve my latest campaign.");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText(/Use the campaign workspace for campaign decisions/)).toBeVisible();
  await page.getByRole("button", { name: "Repeat customers" }).click();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("Identified buyers", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Customer segments in Growth Insights" })).toBeVisible();
  await page.getByRole("link", { name: "Growth Scorecard" }).click();
  await expect(page.getByRole("heading", { name: "Average order value" })).toBeVisible();
  await expect(page.getByText("Comparable previous-period sales are unavailable.")).toBeVisible();
  await expect(page.getByText("No waste observations were recorded in this period.")).toBeVisible();
});

test("sparse-history exploration uses an eligible offer and previews localized copy", async ({ page, request }) => {
  const merchant = "dairy-sparse";
  await reset(request, merchant);
  await confirmProfile(page, merchant, "dairy", "repeat_visits");
  await page.goto(`/today?merchant=${merchant}&tab=recommendations`);
  await page.getByRole("button", { name: "Explore eligible offers" }).click();
  const card = page.locator("article").first();
  await expect(card.getByRole("heading", { name: "Invite regular buyers to restock" })).toBeVisible();
  await card.getByText("Evidence and assumptions", { exact: true }).click();
  await expect(card.getByText(/forecast uses a conservative category prior/)).toBeVisible();
  const copy = card.locator("details").filter({ has: page.getByText("Offer copy", { exact: true }) });
  await copy.getByText("Offer copy", { exact: true }).click();
  for (const locale of ["en", "hi", "mr"]) {
    await copy.getByLabel("Language").selectOption(locale);
    await copy.getByRole("button", { name: "Preview" }).click();
    await expect(copy.getByRole("status")).toHaveAttribute("lang", locale);
    await expect(copy.getByRole("status")).toContainText("₹");
  }
});

test("anonymous orders run a time-slot switchback with a paired result", async ({ page, request }) => {
  const merchant = "bakery-switchback";
  await reset(request, merchant);
  await confirmProfile(page, merchant, "bakery", "basket_value");
  await page.goto(`/today?merchant=${merchant}&tab=recommendations`);
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  const card = page.locator("article").first();
  await expect(card.getByText("Public offer in treatment slots", { exact: true })).toBeVisible();
  await card.getByText("Time-slot switchback schedule", { exact: true }).click();
  await expect(card.getByText(/· Treatment offer ·/)).toHaveCount(4);
  await expect(card.getByText(/· Control ·/)).toHaveCount(4);
  await card.getByRole("button", { name: "Approve and schedule" }).click();
  await expect(page.getByText(/Campaign scheduled with matched treatment and control slots/)).toBeVisible();
  await page.getByRole("link", { name: "Campaigns" }).click();
  await page.getByRole("button", { name: "Finish experiment" }).click();
  await expect(page.getByRole("heading", { name: /Measured synthetic outcome/ })).toBeVisible();
  await expect(page.getByText("95% interval per slot", { exact: true })).toBeVisible();
});
