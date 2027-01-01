import path from "node:path";
import { expect, test } from "@playwright/test";
import { choose, section } from "./helpers";

// Also needs the demo bank: `docker compose --profile demo up -d --wait`.
const DEMO = process.env.DEMO_URL ?? "http://demo:9000";
const sample = path.resolve(__dirname, "../../samples/transfers-api.yaml");

test("from an API description to bug reports", async ({ page }) => {
  test.setTimeout(200_000);
  await page.goto("/register");
  await page.getByLabel("Name").fill("Tess");
  await page.getByLabel("Email").fill(`tess-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Name").fill("Demo bank");
  await page.getByRole("button", { name: "Create project" }).click();

  await choose(page, "Type of document", "API specification");
  await page.locator("input[type=file]").setInputFiles(sample);
  await expect(page.getByRole("link", { name: "transfers-api" })).toBeVisible({ timeout: 45_000 });

  await section(page, "Runs").click();
  await page.getByRole("button", { name: "Set addresses" }).click();
  await page.getByLabel("Application").fill(DEMO);
  await page.getByLabel("API", { exact: true }).fill(`${DEMO}/api`);
  await page.getByRole("button", { name: "Save" }).click();
  for (const [name, value] of [
    ["token", "demo-token"],
    ["password", "demo-password"],
  ]) {
    await page.getByRole("button", { name: "Set a variable" }).click();
    await page.getByLabel("Name").fill(name);
    await page.getByLabel("Value").fill(value);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("button", { name: `Delete the variable ${name}` })).toBeVisible();
  }

  await section(page, "Tests").click();
  await page.getByRole("button", { name: "Generate tests" }).click();
  await page.getByRole("button", { name: "Generate", exact: true }).click();
  await expect(page.getByText("28 tests were added")).toBeVisible({ timeout: 45_000 });

  await page.getByRole("button", { name: "New test" }).click();
  await page.getByLabel("Test Scenario").fill("The confirmation shows the fee");
  await choose(page, "Who carries it out", "QAMind, in a browser");
  await page.getByLabel("Browser steps").fill("dance");
  await page.getByRole("button", { name: "Add test" }).click();
  await expect(page.getByText("is not a step QAMind knows")).toBeVisible();
  await page
    .getByLabel("Browser steps")
    .fill(
      [
        'open "/"',
        'fill field "Email" with "ana@example.com"',
        'fill field "Password" with "{{password}}"',
        'click button "Sign in"',
        'choose "Oak Street Dental" in field "Payee"',
        'fill field "Amount" with "25"',
        'click button "Send"',
        'see heading "Transfer sent"',
        'see text "Fee"',
      ].join("\n"),
    );
  await page.getByLabel("This test creates, changes or deletes data").check();
  await page.getByRole("button", { name: "Add test" }).click();
  const added = page.getByRole("dialog", { name: "The confirmation shows the fee" });
  await expect(added).toContainText('see text "Fee"');
  await added.getByRole("button", { name: "Close" }).click();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export" }).click();
  await page.getByRole("link", { name: "Download Postman" }).click();
  expect((await download).suggestedFilename()).toBe("qamind.postman_collection.json");

  await page.getByRole("button", { name: "Run 29 tests" }).click();
  await page.getByLabel("Include the").check();
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText("finished", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Export report" })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("4 failed")).toBeVisible();
  await expect(page.getByText("25 passed")).toBeVisible();
  const report = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export report (HTML)" }).click();
  expect((await report).suggestedFilename()).toBe("qamind-run-1.html");

  await page.getByLabel("Show only failed and blocked tests").check();
  await page.getByText("The confirmation shows the fee").click();
  await expect(page.getByText("There is no text “Fee” on the page.").first()).toBeVisible();
  const screenshot = page.getByAltText("Screenshot of the page when the test ended");
  await expect(screenshot).toBeVisible();
  expect(await screenshot.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(300);
  const video = page.locator("video");
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Investigate failures" }).click();
  const why = page.getByRole("region", { name: "Why tests failed" });
  await expect(why.getByRole("link", { name: /^Open BUG-/ })).toHaveCount(3, { timeout: 45_000 });
  await why.getByRole("listitem").filter({ hasText: "shows the fee" }).getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Steps to reproduce" })).toBeVisible();
  await expect(page.getByAltText("Screenshot of the page when the test failed")).toBeVisible();
  await expect(page.getByText("40% sure")).toBeVisible();
  await choose(page, "Status", "Confirmed");
  await page.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Title").fill("The fee is not shown");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("heading", { name: "The fee is not shown" })).toBeVisible();

  await section(page, "Bugs").click();
  await expect(page.getByRole("row").filter({ hasText: "The fee is not shown" })).toContainText("Confirmed");
  await page.getByRole("button", { name: "New bug" }).click();
  await page.getByLabel("Title").fill("Confirmation has no fee");
  await page.getByLabel("Actual result").fill("There is no text Fee on the page after sending 25 to Oak Street Dental");
  await page.getByRole("button", { name: "Add bug" }).click();
  await page.getByRole("button", { name: "Check for duplicates" }).click();
  await expect(page.getByRole("region", { name: "Possible duplicates" }).getByRole("link")).not.toHaveCount(0);

  await section(page, "Bugs").click();
  await page.getByRole("button", { name: "Connect issue tracker" }).click();
  await page.getByLabel("Address").fill("https://github.com/only-owner");
  await page.getByLabel("Token").fill("not-a-real-token");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Give the full address")).toBeVisible();
});
