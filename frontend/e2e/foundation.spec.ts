import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { choose, section } from "./helpers";

const samples = path.resolve(__dirname, "../../samples");

async function register(page: Page, name: string) {
  const email = `${name.toLowerCase()}-${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  return email;
}

test("from sign-up to findings", async ({ page, browser }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await register(page, "Ana");

  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name").fill("Mobile banking");
  await page.getByRole("button", { name: "Create project" }).click();

  const picker = page.locator("input[type=file]");
  await picker.setInputFiles([`${samples}/instant-transfers.md`, `${samples}/transfer-limits-policy.md`]);
  await page.getByRole("link", { name: "transfer-limits-policy" }).waitFor();
  await picker.setInputFiles(`${samples}/instant-transfers.md`);
  await expect(page.getByText("already has a document with exactly this content")).toBeVisible();

  await page.getByRole("link", { name: "instant-transfers" }).click();
  await page.getByRole("button", { name: "Analyze requirements" }).click();
  await expect(page.getByRole("button", { name: "Analyze again" })).toBeVisible({ timeout: 45_000 });

  const finding = page.getByRole("listitem").filter({ hasText: "is not defined" }).first();
  await finding.getByRole("button", { name: "Show in document" }).click();
  await expect(page.locator("mark[data-selected]").first()).toBeInViewport();

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export findings" }).click();
  expect((await download).suggestedFilename()).toBe("requirement-analysis.md");

  await section(page, "Knowledge base").click();
  await page.getByLabel("Question").fill("How much can a recently added payee receive?");
  await page.getByRole("button", { name: /^(Search|Ask)$/ }).click();
  await page.getByRole("link", { name: "transfer-limits-policy" }).first().click();
  await expect(page.locator("mark[data-selected]").first()).toBeVisible();

  // A second person, invited as a viewer.
  const other = await (await browser.newContext()).newPage();
  const email = await register(other, "Vic");
  await section(page, "Settings").click();
  await page.getByLabel("Add someone by email").fill(email);
  await choose(page, "Role", "Viewer");
  await page.getByRole("button", { name: "Add person" }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await other.reload();
  await other.getByRole("main").getByRole("link", { name: "Mobile banking" }).click();
  await section(other, "Documents").click();
  await expect(other.getByRole("link", { name: "instant-transfers" })).toBeVisible();
  await expect(other.getByRole("button", { name: "Choose files" })).toHaveCount(0);
  await expect(other.getByRole("link", { name: "Settings" })).toHaveCount(0);

  await section(page, "Activity").click();
  await expect(page.getByText(`added ${email} as viewer`)).toBeVisible();
});
