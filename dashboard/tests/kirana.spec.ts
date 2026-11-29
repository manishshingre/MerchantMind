import { expect, test } from "@playwright/test";

test("kirana merchant measures a bundle and sees the loyalty audience", async ({ page, request }) => {
  const api = process.env.E2E_API_URL;
  if (!api || !process.env.E2E_DASHBOARD_URL) {
    throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
  }
  const reset = await request.post(`${api}/api/v1/demo/merchants/kirana/reset`, { data: { confirm: true } });
  await expect(reset).toBeOK();

  const profile = "/business-profile?merchant=kirana";
  const recommendations = "/today?merchant=kirana&tab=recommendations";
  await page.goto(profile);
  await page.getByLabel("Describe what you sell or which services you offer").fill("We sell rice, dal, atta and spices.");
  await page.locator("#growth-objective").selectOption("basket_value");
  await page.getByLabel("Category", { exact: true }).selectOption("kirana");
  await page.getByRole("button", { name: "Confirm category" }).click();
  await expect(page.getByText("Confirmed as Kirana.", { exact: true })).toBeVisible();

  await page.goto(recommendations);
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  const offer = page.locator("article").first();
  await expect(offer.getByRole("heading", { name: "Bundle complementary grocery items" })).toBeVisible();
  await expect(offer.getByText("Rice (1 kg) + Toor dal (500 g)")).toBeVisible();
  await offer.getByRole("button", { name: "Approve and schedule" }).click();
  await expect(page.getByRole("status")).toContainText("Campaign scheduled");
  await page.getByRole("navigation", { name: "Merchant workspace" }).getByRole("link", { name: "Campaigns" }).click();
  await page.getByRole("button", { name: "Finish experiment" }).click();
  await expect(page.getByRole("heading", { name: /Measured synthetic outcome · profitable/i })).toBeVisible();

  await page.goto(profile);
  await page.locator("#growth-objective").selectOption("repeat_visits");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Business profile saved.", { exact: true })).toBeVisible();
  await page.goto(recommendations);
  await page.getByRole("button", { name: "Generate recommendations" }).click();
  await expect(offer.getByRole("heading", { name: "Reward recent repeat shoppers" })).toBeVisible();
  await expect(offer.getByText("Recent repeat buyers", { exact: true })).toBeVisible();
});
