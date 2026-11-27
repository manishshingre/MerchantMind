import { expect, test } from "@playwright/test";

const merchants = [
  {
    id: "bakery", category: "bakery", categoryName: "Bakery",
    description: "We bake sourdough bread, butter croissants, and brownies every morning.",
    slowHour: "15:00–16:00", pair: "Filter coffee + Butter croissant",
  },
  {
    id: "salon", category: "barbershop", categoryName: "Barbershop",
    description: "Our barbers offer men's haircuts, beard trims, and hot towel shaves.",
    slowHour: "14:00–15:00", pair: "Beard trim + Haircut",
  },
];

for (const merchant of merchants) {
  test(`${merchant.id} completes the Stage 1 journey`, async ({ page, request }, testInfo) => {
    const api = process.env.E2E_API_URL;
    if (!api || !process.env.E2E_DASHBOARD_URL) {
      throw new Error("Start the isolated stack with bash scripts/test-stage1.sh.");
    }
    const reset = await request.post(`${api}/api/v1/demo/merchants/${merchant.id}/reset`, { data: { confirm: true } });
    await expect(reset).toBeOK();

    await page.goto(`/today?merchant=${merchant.id}`);
    await expect(page.getByRole("heading", { name: "Today" })).toBeVisible();
    const header = page.getByRole("navigation", { name: "Dashboard", exact: true });
    await header.getByRole("link", { name: "Business profile" }).click();
    await page.getByLabel("Describe what you sell or which services you offer").fill(merchant.description);
    await page.getByRole("button", { name: "Suggest category" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Category suggestions are unavailable" })).toBeVisible();
    await page.reload();
    await expect(page.getByLabel("Describe what you sell or which services you offer")).toHaveValue(merchant.description);
    await page.getByLabel("Category", { exact: true }).selectOption(merchant.category);
    await page.getByRole("button", { name: "Confirm category" }).click();
    await expect(page.getByText(`Confirmed as ${merchant.categoryName}.`, { exact: true })).toBeVisible();

    await header.getByRole("link", { name: "Growth insights" }).click();
    await expect(page.getByText(merchant.slowHour, { exact: true })).toBeVisible();
    await expect(page.getByText(merchant.pair, { exact: true })).toBeVisible();
    await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
    await page.getByRole("button", { name: "Search public sources" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Live research is unavailable" })).toBeVisible();
    await expect(page.getByText("MerchantMind Stage 1 curated playbook", { exact: true })).toBeVisible();

    await header.getByRole("link", { name: "Today" }).click();
    const tabs = page.getByRole("navigation", { name: "Merchant workspace" });
    await tabs.getByRole("link", { name: "Guardrails" }).click();
    await expect(page.getByRole("heading", { name: "Current offer limits" })).toBeVisible();
    await tabs.getByRole("link", { name: "Recommendations" }).click();
    await page.getByRole("button", { name: "Generate recommendations" }).click();
    const offer = page.locator("article").first();
    await expect(offer.getByRole("heading", { name: "Model forecast" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    await offer.getByText("Edit offer", { exact: true }).click();
    await offer.getByLabel("Discount (%)").fill("7");
    await offer.getByRole("button", { name: "Save new version" }).click();
    await expect(offer.getByText(/Version 2 · pending/)).toBeVisible();
    await offer.getByRole("button", { name: "Approve and schedule" }).click();
    await expect(page.getByRole("status")).toContainText("Campaign scheduled");
    await tabs.getByRole("link", { name: "Campaigns" }).click();
    const campaign = page.locator("article").first();
    await expect(campaign.getByText("Treatment assigned", { exact: true })).toBeVisible();
    await expect(campaign.getByText("Holdout assigned", { exact: true })).toBeVisible();
    await expect(campaign.getByText(/Scheduled · Simulated delivery/i)).toBeVisible();
    await campaign.getByRole("button", { name: "Finish experiment" }).click();
    await expect(campaign.getByRole("heading", { name: /Measured synthetic outcome · profitable/i })).toBeVisible();
    await expect(campaign.getByText("95% interval per assigned buyer", { exact: true })).toBeVisible();
    await expect(campaign.getByText("Next action", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    if (testInfo.project.name === "desktop") {
      page.once("dialog", (dialog) => dialog.accept());
      await page.getByRole("button", { name: "Reset merchant demo" }).click();
      await expect(page.getByText("Approve a recommendation to schedule the first campaign.")).toBeVisible();
    }
  });
}
