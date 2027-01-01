import { readdirSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { section } from "./helpers";

const sample = path.resolve(__dirname, "../../samples/send-money-design");
const files = readdirSync(sample).filter((f) => f !== "design-tokens.json");

test("from a design to its review", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Dee");
  await page.getByLabel("Email").fill(`dee-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name").fill("Mobile banking");
  await page.getByRole("button", { name: "Create project" }).click();
  await section(page, "Designs").click();

  await page.getByRole("button", { name: "Import from Figma" }).click();
  await page.getByLabel("Title").fill("Wrong link");
  await page.getByLabel("Link").fill("https://example.com/design/abc");
  await page.getByLabel("Figma access token").fill("figd_not-a-real-token");
  await page.getByRole("button", { name: "Import design" }).click();
  await expect(page.getByText("This is not a link to a Figma design")).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();

  await page.getByLabel("Design tokens file").setInputFiles(`${sample}/design-tokens.json`);
  await expect(page.getByText("values in design-tokens.json")).toBeVisible();

  await page.getByRole("button", { name: "Add pictures" }).click();
  await page.getByLabel("Title").fill("Send money");
  await page.getByLabel("Files").setInputFiles(files.map((f) => path.join(sample, f)));
  await page.getByRole("button", { name: "Add design" }).click();
  await page.getByRole("link", { name: "Send money" }).click();
  await expect(page.getByRole("img")).toHaveCount(5);

  await page.getByRole("button", { name: "Review design" }).click();
  await expect(page.getByRole("button", { name: "Review again" })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByRole("region", { name: "Design readiness" })).toContainText("Not ready");

  const finding = page.getByRole("listitem").filter({ hasText: "Controls are smaller than 24" });
  await finding.getByRole("button", { name: "Show on screen 3" }).click();
  await expect(page.locator("button[data-selected]")).toBeInViewport();

  await page.getByRole("button", { name: /^Missing/ }).click();
  await expect(page.getByRole("heading", { name: "No error state" })).toBeVisible();
  await page.getByRole("button", { name: /^Test cases/ }).click();
  await expect(page.getByText("works with a keyboard").first()).toBeVisible();

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export review" }).click();
  expect((await download).suggestedFilename()).toBe("design-review.md");

  await section(page, "Designs").click();
  await expect(page.getByRole("main").getByRole("listitem").filter({ hasText: "Send money" })).toContainText("Not ready");
});
