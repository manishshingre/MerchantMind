import { expect, test } from "@playwright/test";

test("apparel merchant sees seasonal stock evidence and can bundle complementary items", async ({ page, request }) => {
  const api = process.env.E2E_API_URL;
  if (!api || !process.env.E2E_DASHBOARD_URL) {
    throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
  }
  const demo = `${api}/api/v1/demo/merchants/apparel`;
  await expect(await request.post(`${demo}/reset`, { data: { confirm: true } })).toBeOK();
  const profile = "/business-profile?merchant=apparel";
  const recommendations = "/today?merchant=apparel&tab=recommendations";

  await page.goto(profile);
  await page.getByLabel("Describe what you sell or which services you offer").fill("We sell shirts, belts and winter jackets.");
  await page.locator("#growth-objective").selectOption("reduce_waste");
  await page.getByLabel("Category", { exact: true }).selectOption("apparel");
  await page.getByRole("button", { name: "Confirm category" }).click();
  await expect(page.getByText("Confirmed as Apparel.", { exact: true })).toBeVisible();

  await page.goto(recommendations);
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  const offer = page.locator("article").first();
  await expect(offer.getByRole("heading", { name: "Clear confirmed end-of-season stock" })).toBeVisible();
  await expect(offer.getByText(/Winter jacket/)).toBeVisible();
  await offer.getByText("Evidence and assumptions", { exact: true }).click();
  await expect(offer.getByText(/Merchant confirmed 12 units. Markdown ends/)).toBeVisible();

  const response = await request.get(`${demo}/stock-observations`);
  await expect(response).toBeOK();
  const [stock] = await response.json();
  await expect(await request.post(`${demo}/clock/advance`, { data: { as_of: stock.markdown_ends_at } })).toBeOK();
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  await expect(page.getByText("Winter jacket: the seasonal markdown window has ended.")).toBeVisible();

  await page.goto(profile);
  await page.locator("#growth-objective").selectOption("basket_value");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Business profile saved.", { exact: true })).toBeVisible();
  await page.goto(recommendations);
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  await expect(offer.getByRole("heading", { name: "Bundle complementary apparel items" })).toBeVisible();
  await expect(offer.getByText("Cotton shirt + Woven belt")).toBeVisible();
});
