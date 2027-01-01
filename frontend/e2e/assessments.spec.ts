import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { section } from "./helpers";

// Also needs the demo bank: `docker compose --profile demo up -d --wait`.
const DEMO = process.env.DEMO_URL ?? "http://demo:9000";
const sample = path.resolve(__dirname, "../../samples/transfers-api.yaml");
const shots = process.env.SCREENSHOTS;

const look = async (page: Page, name: string) => {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(wide, "nothing sticks out of the page").toBeLessThanOrEqual(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map((v) => `${name}: ${v.id} at ${v.nodes.map((n) => n.target).join(" | ")}`)).toEqual([]);
  if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
};

test.use({ contextOptions: { reducedMotion: "reduce" } }); // nothing is measured halfway through a fade

test("performance, security and the sign-off of a release", async ({ page, baseURL }) => {
  test.setTimeout(240_000);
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

  // Nothing is sent before an owner allows it.
  await page.goto(`${project}/performance`);
  await expect(page.getByRole("heading", { name: "Nothing was measured yet" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Test the performance" })).toBeDisabled();
  await page.getByRole("main").getByRole("link", { name: "Settings" }).click();
  await page.getByLabel(/^This is a test system/).check();
  await page.getByRole("button", { name: "Allow these tests" }).click();
  await expect(page.getByRole("button", { name: "End permission" })).toBeVisible();
  await page.getByLabel("Oldest evidence, in days").fill("7");
  await page.getByRole("button", { name: "Save quality gates" }).click();
  await expect(page.getByText("Quality gates saved")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Oldest evidence, in days")).toHaveValue("7");
  await look(page, "settings");

  await section(page, "Performance").click();
  await page.getByRole("button", { name: "Test the performance" }).click();
  await page.getByLabel("Users at once").fill("8");
  await page.getByLabel("Seconds", { exact: true }).fill("15");
  await look(page, "performance-start");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Testing the performance" })).toBeVisible();
  await expect(page.getByText(/requests sent/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Result" }).getByText("Within the limits").first()).toBeVisible({
    timeout: 45_000,
  });
  await look(page, "performance");

  await section(page, "Security").click();
  await page.getByRole("button", { name: "Scan the security" }).click();
  await look(page, "security-start");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  const findings = page.getByRole("region", { name: "Findings" });
  await expect(findings.getByRole("heading", { name: "Data without signing in" })).toBeVisible({ timeout: 45_000 });
  await page.getByText("Broken Access Control").first().click();
  await expect(page.getByText("Sign-in is required")).toBeVisible();
  await page.getByRole("button", { name: "Write a bug report for Data without signing in" }).click();
  await expect(page.getByRole("link", { name: "Open BUG-1" })).toBeVisible();
  await look(page, "security");

  await section(page, "Sign-off").click();
  await page.getByRole("button", { name: "Judge a release" }).click();
  await page.getByLabel("Release", { exact: true }).fill("Version 2.4");
  await page.getByLabel("Every automated test").check();
  await look(page, "sign-off-start");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByText("Run the tests")).toBeVisible();
  await expect(page.getByRole("heading", { name: "NO-GO" })).toBeVisible({ timeout: 90_000 });
  const evidence = page.getByRole("region", { name: "Evidence" });
  await expect(evidence.getByText("No evidence").first()).toBeVisible();
  await page.getByRole("button", { name: "Approve the release" }).click();
  await expect(page.getByText("Write down why, because this differs from the recommendation.")).toBeVisible();
  await page.getByLabel("Reason").fill("The transfer page is off in this version.");
  await page.getByRole("button", { name: "Don’t approve" }).click();
  await expect(page.getByRole("heading", { name: "Not approved" })).toBeVisible();
  await look(page, "sign-off");
  const [report] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Export report (HTML)" }).click(),
  ]);
  expect(readFileSync(await report.path(), "utf8")).toContain("NO-GO");

  await section(page, "Activity").click();
  await expect(page.getByText("did not approve the release")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 800 });
  for (const name of ["performance", "security", "sign-off"]) {
    await page.goto(`${project}/${name}`);
    await page.getByRole("table").getByRole("link").first().click();
    await expect(page.getByRole("link", { name: "Export report (HTML)" })).toBeVisible();
    await look(page, `phone-${name}`);
  }
});
