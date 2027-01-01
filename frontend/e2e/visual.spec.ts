import { readFileSync } from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { section } from "./helpers";

// Also needs the demo bank: `docker compose --profile demo up -d --wait`.
const DEMO = process.env.DEMO_URL ?? "http://demo:9000";
const folder = path.resolve(__dirname, "../../samples/northbank-design");
const shots = process.env.SCREENSHOTS;

const look = async (page: Page, name: string) => {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(wide, "nothing sticks out of the page").toBeLessThanOrEqual(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"])
    .analyze();
  expect(violations.map((v) => `${name}: ${v.id} at ${v.nodes.map((n) => n.target).join(" | ")}`)).toEqual([]);
  if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });
};

test.use({ contextOptions: { reducedMotion: "reduce" } });

test("compare a page with its desktop and phone design", async ({ page, baseURL }) => {
  test.setTimeout(120_000);
  const send = async (method: string, address: string, data?: object) => {
    const reply = await page.request.fetch(`/api${address}`, { method, data, headers: { origin: baseURL! } });
    expect(reply.ok(), `${address}: ${await reply.text()}`).toBeTruthy();
    return reply.status() === 204 ? null : reply.json();
  };
  await send("POST", "/auth/register", { name: "Vera", email: `vera-${Date.now()}@example.com`, password: "correct horse battery" });
  const project = `/projects/${(await send("POST", "/projects", { name: "Northbank" })).id}`;
  await send("PUT", `${project}/test-environment`, { app_url: DEMO, api_url: "" });

  await page.goto(`${project}/visual`);
  await expect(page.getByRole("button", { name: "Compare a page" })).toBeDisabled();
  await look(page, "visual-empty");
  await section(page, "Designs").click();
  const form = new FormData();
  form.set("title", "Send money");
  for (const name of ["northbank.json", "Send money, desktop.png", "Send money, phone.png"]) {
    form.append("files", new File([readFileSync(path.join(folder, name))], name));
  }
  const added = await page.request.post(`/api${project}/designs`, { multipart: form, headers: { origin: baseURL! } });
  expect(added.ok(), await added.text()).toBeTruthy();

  await page.goto(`${project}/visual`);
  await page.getByRole("button", { name: "Compare a page" }).click();
  await expect(page.getByLabel(/Send money, desktop/)).toBeChecked();
  await expect(page.getByLabel(/Send money, phone/)).toBeChecked();
  await page.getByLabel("Page", { exact: true }).fill("/pay");
  await look(page, "visual-start");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("region", { name: "Result" }).getByText("Differs from the design").first()).toBeVisible({ timeout: 60_000 });
  const findings = page.getByRole("region", { name: "Findings" });
  await expect(findings.getByRole("heading", { name: "“Cancel” is missing" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Application: Send money, desktop" })).toBeVisible();
  await look(page, "visual");

  await findings.getByRole("button", { name: /^Show “The box of “Continue” has another width/ }).click();
  await expect(page.getByRole("img", { name: "Application: Send money, phone" })).toBeVisible();
  await expect(page.getByText("390 px wide.")).toBeVisible();
  await look(page, "visual-phone-screen");
  await findings.getByRole("button", { name: "Write a bug report for “Cancel” is missing" }).click();
  await expect(page.getByRole("link", { name: "Open BUG-1" })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 800 });
  await look(page, "phone-visual");
});
