import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { section } from "./helpers";

const folder = path.resolve(__dirname, "../../samples");

test("new test cases follow the samples", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Sam");
  await page.getByLabel("Email").fill(`sam-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name").fill("Transfers");
  await page.getByRole("button", { name: "Create project" }).click();
  await page.locator("input[type=file]").setInputFiles(path.join(folder, "instant-transfers.md"));
  await expect(page.getByRole("link", { name: "instant-transfers" })).toBeVisible({ timeout: 45_000 });

  await section(page, "Tests").click();
  await page.getByRole("button", { name: "Paste samples" }).click();
  const text = page.getByLabel("Sample test cases").last();
  await text.fill("hello");
  await page.getByRole("button", { name: "Add samples" }).click();
  await expect(page.getByText("The columns are not clear")).toBeVisible();
  await text.fill(readFileSync(path.join(folder, "sample-test-cases.csv"), "utf-8"));
  await page.getByRole("button", { name: "Add samples" }).click();
  const samples = page.getByRole("region", { name: "Sample test cases" });
  await expect(samples.getByRole("listitem")).toHaveCount(2);

  await page.getByRole("button", { name: "Generate tests" }).click();
  await expect(page.getByText("follow your 2 samples: TC-1, TC-2")).toBeVisible();
  await page.getByRole("button", { name: "Generate", exact: true }).click();
  await expect(page.getByText("They follow 2 samples.")).toBeVisible({ timeout: 45_000 });
  const made = page.getByRole("button", { name: "Verify that a customer can send an instant transfer to a saved payee" });
  await expect(made).toBeVisible();

  await made.click();
  await page.getByRole("button", { name: "Use as sample" }).click();
  await expect(page.getByRole("button", { name: "Stop using as sample" })).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await expect(samples.getByRole("listitem")).toHaveCount(3);
  await page.getByRole("button", { name: "Stop using TC-1 as a sample" }).click();
  await expect(samples.getByRole("listitem")).toHaveCount(2);
});
