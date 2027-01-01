import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { choose, section } from "./helpers";

// Also needs the demo bank: `docker compose --profile demo up -d --wait`.
const DEMO = process.env.DEMO_URL ?? "http://demo:9000";
const sample = path.resolve(__dirname, "../../samples/transfers-api.yaml");

const DIFF = `diff --git a/bank/transfers.py b/bank/transfers.py
--- a/bank/transfers.py
+++ b/bank/transfers.py
@@ -10,3 +10,3 @@ def create_transfer(payee_id, amount):
     @app.post("/api/transfers")
-    if amount > LIMIT:
+    if amount >= LIMIT:
     return save(amount)
`;

test("from a code change to a release decision", async ({ page, baseURL }) => {
  test.setTimeout(150_000);
  // The first steps have their own tests, so they go straight to the API here.
  const send = async (method: string, address: string, data?: object) => {
    const reply = await page.request.fetch(`/api${address}`, { method, data, headers: { origin: baseURL! } });
    expect(reply.ok(), `${address}: ${await reply.text()}`).toBeTruthy();
    return reply.status() === 204 ? null : reply.json();
  };
  await send("POST", "/auth/register", {
    name: "Rosa",
    email: `rosa-${Date.now()}@example.com`,
    password: "correct horse battery",
  });
  const project = `/projects/${(await send("POST", "/projects", { name: "Demo bank" })).id}`;
  const file = { name: "transfers-api.yaml", mimeType: "text/yaml", buffer: readFileSync(sample) };
  const upload = await page.request.post(`/api${project}/documents`, { multipart: { kind: "api_spec", file } });
  const document = (await upload.json()).id;
  await expect
    .poll(async () => (await send("GET", `${project}/documents`))[0].status, { timeout: 45_000 })
    .toBe("ready");
  await send("PUT", `${project}/test-environment`, { app_url: DEMO, api_url: `${DEMO}/api` });
  await send("PUT", `${project}/test-environment/variables/token`, { value: "demo-token" });
  await send("POST", `${project}/tests/generate`, { document_id: document });
  await expect.poll(async () => (await send("GET", `${project}/tests`)).length, { timeout: 45_000 }).toBe(28);

  await page.goto(`${project}/dashboard`);
  await expect(page.getByRole("heading", { name: "Not enough known to release" })).toBeVisible();

  await section(page, "Regression").click();
  await page.getByRole("button", { name: "Add a change" }).click();
  await choose(page, "Where it comes from", "A diff, from any Git server or your computer");
  await page.getByLabel("Title").fill("Refuse transfers at the limit");
  await page.getByLabel("Diff", { exact: true }).fill("not a diff");
  await page.getByRole("button", { name: "Plan the tests" }).click();
  await expect(page.getByText("This isn't a diff.")).toBeVisible();
  await page.getByLabel("Diff", { exact: true }).fill(DIFF);
  await page.getByRole("button", { name: "Plan the tests" }).click();
  await expect(page.getByRole("heading", { name: "Refuse transfers at the limit" })).toBeVisible();
  const risk = page.getByRole("region", { name: "Risk" });
  await expect(risk.getByText("Touches money")).toBeVisible({ timeout: 45_000 });

  const suite = page.getByRole("region", { name: "Regression suite" });
  await expect(suite.getByText("Must run")).toBeVisible();
  const belongs = suite.getByRole("group", { name: "Does it belong here?" }).first();
  await belongs.getByRole("button", { name: "No" }).click();
  await suite.getByLabel("Why it is wrong").fill("Checked by the payments team");
  await suite.getByRole("button", { name: "Save reason" }).click();
  await expect(suite.getByText("Checked by the payments team")).toBeVisible();
  await suite.getByLabel("Include tests that change data").check();
  await suite.getByRole("button", { name: /^Run \d+ tests$/ }).click();
  await expect(page.getByRole("link", { name: "Export report" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("link", { name: "for this change" }).click();
  await expect(page.getByRole("link", { name: "Run 1" })).toBeVisible();

  await section(page, "Dashboard").click();
  await expect(page.getByRole("heading", { name: "Not ready to release" })).toBeVisible();
  await page.getByRole("button", { name: /^Run 1,/ }).focus();
  await expect(page.getByRole("presentation").getByText("failed")).toBeVisible();
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(wide, "nothing sticks out of the page").toBeLessThanOrEqual(0);
  await page.getByText("What the agents learned from you").click();
  await expect(page.getByText("Checked by the payments team")).toBeVisible();

  await section(page, "Settings").click();
  await page.getByLabel("Tests that pass, in percent").fill("80");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Create a key" }).click();
  await page.getByRole("dialog").getByLabel("Name").fill("GitHub");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("dialog").getByText(/^qam_/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Delete the key GitHub" })).toBeVisible();
  await page.getByText("Set up a pipeline").click();
  await expect(page.getByText("QAMIND_KEY: ${{ secrets.QAMIND_KEY }}")).toBeVisible();
});
