import { expect, test } from "@playwright/test";

test("café merchant can confirm manually and run a complementary offer", async ({ page, request }) => {
  const api = process.env.E2E_API_URL;
  if (!api || !process.env.E2E_DASHBOARD_URL) {
    throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
  }
  const reset = await request.post(`${api}/api/v1/demo/merchants/cafe/reset`, { data: { confirm: true } });
  await expect(reset).toBeOK();

  await page.goto("/business-profile?merchant=cafe");
  const description = "We run a café serving espresso, sandwiches and pastries.";
  const descriptionField = page.getByLabel("Describe what you sell or which services you offer");
  await descriptionField.fill(description);
  await page.locator("#growth-objective").selectOption("basket_value");
  const category = page.getByLabel("Category", { exact: true });
  await category.selectOption("cafe");
  await page.getByRole("button", { name: "Suggest category" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Category suggestions are unavailable" })).toBeVisible();
  await expect(descriptionField).toHaveValue(description);
  await expect(category).toHaveValue("cafe");
  await page.getByRole("button", { name: "Confirm category" }).click();
  await expect(page.getByText("Confirmed as Café.", { exact: true })).toBeVisible();

  await page.reload();
  await expect(page.getByText("Confirmed as Café.", { exact: true })).toBeVisible();
  const sandwichCost = page.locator('input[name="sandwich-cost"]');
  await sandwichCost.fill("");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Business profile saved.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(sandwichCost).toHaveValue("");
  await page.goto("/today?merchant=cafe&tab=recommendations");
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  await expect(page.getByText(/add current costs for Grilled sandwich/)).toBeVisible();

  await page.goto("/business-profile?merchant=cafe");
  await sandwichCost.fill("62");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Business profile saved.", { exact: true })).toBeVisible();
  await page.goto("/today?merchant=cafe&tab=recommendations");
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  const offer = page.locator("article").first();
  await expect(offer.getByRole("heading", { name: "Offer a complementary menu add-on" })).toBeVisible();
  await expect(offer.getByText(/Grilled sandwich \+ Espresso/)).toBeVisible();
  await offer.getByRole("button", { name: "Approve and schedule" }).click();
  await expect(page.getByRole("status")).toContainText("Campaign scheduled");
  await page.getByRole("navigation", { name: "Merchant workspace" }).getByRole("link", { name: "Campaigns" }).click();
  await page.getByRole("button", { name: "Finish experiment" }).click();
  await expect(page.getByRole("heading", { name: /Measured synthetic outcome · profitable/i })).toBeVisible();
});
