import { expect, test } from "@playwright/test";

test("dairy clearance shows confirmed stock or explains why it is unavailable", async ({ page, request }) => {
  const api = process.env.E2E_API_URL;
  if (!api || !process.env.E2E_DASHBOARD_URL) {
    throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
  }

  for (const merchant of ["dairy", "dairy-sparse"]) {
    const reset = await request.post(`${api}/api/v1/demo/merchants/${merchant}/reset`, { data: { confirm: true } });
    await expect(reset).toBeOK();
    await page.goto(`/business-profile?merchant=${merchant}`);
    await page.getByLabel("Describe what you sell or which services you offer").fill("We sell fresh milk, curd and paneer.");
    await page.locator("#growth-objective").selectOption("reduce_waste");
    await page.getByLabel("Category", { exact: true }).selectOption("dairy");
    await page.getByRole("button", { name: "Confirm category" }).click();
    await expect(page.getByText("Confirmed as Dairy.", { exact: true })).toBeVisible();

    await page.goto(`/today?merchant=${merchant}&tab=recommendations`);
    await page.getByRole("button", { name: "Generate recommendations" }).click();
    if (merchant === "dairy") {
      const offer = page.locator("article").first();
      await expect(offer.getByRole("heading", { name: "Clear verified same-day stock" })).toBeVisible();
      await expect(offer.getByText(/Fresh curd cup/)).toBeVisible();
      await offer.getByText("Evidence and assumptions", { exact: true }).click();
      await expect(offer.getByText(/Merchant confirmed 12 units, sell by/)).toBeVisible();
    } else {
      await expect(page.getByText("Why no offer is available")).toBeVisible();
      await expect(page.getByText(/Fresh curd cup: clearance needs a current stock count and sell-by time/)).toBeVisible();
    }
  }
});
