import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { section } from "./helpers";

/** A project with a document, tests and bugs, made through the API. */
async function start(page: Page, baseURL: string) {
  const send = async (method: string, address: string, data?: object) => {
    const reply = await page.request.fetch(`/api${address}`, { method, data, headers: { origin: baseURL } });
    expect(reply.ok(), `${address}: ${await reply.text()}`).toBeTruthy();
    return reply.status() === 204 ? null : reply.json();
  };
  await send("POST", "/auth/register", {
    name: "Max",
    email: `max-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`,
    password: "correct horse battery",
  });
  const project = `/projects/${(await send("POST", "/projects", { name: "Mobile banking" })).id}`;
  const file = {
    name: "transfers.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Transfers\n\nREQ-1 The system must show the fee before a transfer is sent quickly.\n"),
  };
  const document = await (await page.request.post(`/api${project}/documents`, { multipart: { kind: "requirements", file } })).json();
  await expect
    .poll(async () => (await send("GET", `${project}/documents`))[0].status, { timeout: 45_000 })
    .toBe("ready");
  await send("POST", `${project}/documents/${document.id}/analyses`);
  await send("POST", `${project}/tests/generate`, { document_id: document.id });
  await expect.poll(async () => (await send("GET", `${project}/tests`)).length, { timeout: 45_000 }).toBeGreaterThan(0);
  const bug = await send("POST", `${project}/bugs`, {
    title: "The fee is missing",
    severity: "high",
    priority: "medium",
    environment: "",
    steps: ["Open Send money"],
    expected: "The fee",
    actual: "Nothing",
  });
  return { project, document: `${project}/documents/${document.id}`, bug: `${project}/bugs/${bug.id}`, send };
}

const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    // Without motion, nothing is measured halfway through a fade.
    test.use({ colorScheme, contextOptions: { reducedMotion: "reduce" } });

    test("every page is accessible and fits a phone", async ({ page, baseURL }) => {
      test.setTimeout(150_000);
      const problems: string[] = [];
      page.on("pageerror", (e) => problems.push(`${page.url()}: ${e.message}`));
      const check = async (where: string) => {
        const { violations } = await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
          .analyze();
        for (const v of violations) problems.push(`${where}: ${v.id} at ${v.nodes.map((n) => n.target).join(" | ")}`);
      };
      await page.goto("/login");
      await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
      await check("/login");

      const { project, document, bug } = await start(page, baseURL!);
      const sections = ["", "/dashboard", "/designs", "/knowledge", "/tests", "/changes", "/runs", "/bugs", "/activity", "/settings"];
      for (const address of ["/", ...sections.map((s) => project + s), document, bug]) {
        const name = address.replace(project, "") || "/documents";
        await page.setViewportSize({ width: 1280, height: 900 });
        await page.goto(address);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await page.waitForLoadState("networkidle");
        await check(name);
        await page.setViewportSize({ width: 360, height: 740 });
        if ((await sideways(page)) > 0) problems.push(`${name}: sticks out on a phone`);
        await check(`${name} on a phone`);
      }
      expect(problems).toEqual([]);
    });
  });
}

test("keyboard, theme and command palette", async ({ page, baseURL }) => {
  const { project } = await start(page, baseURL!);
  await page.goto(`${project}/dashboard`);
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();

  await page.keyboard.press("g");
  await page.keyboard.press("t");
  await expect(page).toHaveURL(/\/tests$/);
  await expect(page).toHaveTitle(/Tests/);
  await expect(page.getByLabel("Search tests")).toBeVisible();
  await page.keyboard.press("/");
  await expect(page.getByLabel("Search tests")).toBeFocused();
  await page.keyboard.press("g"); // a letter in a text box is only a letter
  await expect(page.getByLabel("Search tests")).toHaveValue("g");
  await page.getByLabel("Search tests").fill("");

  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog");
  await palette.getByRole("combobox").fill("fee is missing");
  await palette.getByRole("option", { name: /The fee is missing/ }).click();
  await expect(page.getByRole("heading", { name: "The fee is missing" })).toBeVisible();

  await page.keyboard.press("?");
  await expect(page.getByRole("dialog")).toContainText("shortcuts");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "Theme" }).click();
  await page.getByRole("menuitem", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("a dashboard in your own order", async ({ page, baseURL }) => {
  const { project } = await start(page, baseURL!);
  await page.goto(`${project}/dashboard`);
  await page.getByRole("button", { name: "Customize" }).click();
  const handles = page.getByRole("button", { name: /^Drag / });
  const before = await handles.allTextContents();
  expect(before.length).toBeGreaterThan(2);

  await page.getByRole("button", { name: `Move ${before[0]} later` }).click();
  await expect(handles.nth(1)).toHaveText(before[0]);

  const from = (await handles.nth(1).boundingBox())!;
  const to = (await handles.nth(0).boundingBox())!;
  await page.mouse.move(from.x + 20, from.y + 10);
  await page.mouse.down();
  await page.mouse.move(to.x + 30, to.y + 20, { steps: 12 });
  await page.mouse.up();
  await expect(handles.first()).toHaveText(before[0]);

  await page.getByRole("button", { name: `Hide ${before[1]}` }).click();
  await expect(handles).toHaveCount(before.length - 1);
  await page.reload();
  await page.getByRole("button", { name: "Customize" }).click();
  await expect(handles).toHaveCount(before.length - 1);
  await page.getByRole("button", { name: "Back to the original" }).click();
  await expect(handles).toHaveText(before);
});

test("bugs move on the board by mouse and by keyboard", async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  const { project } = await start(page, baseURL!);
  await page.goto(project);
  await section(page, "Bugs").click();
  await page.getByRole("button", { name: "Board" }).click();
  const column = (name: string) => page.getByRole("region", { name, exact: true });
  await expect(column("Confirmed")).toContainText("The fee is missing");

  const handle = page.getByRole("button", { name: "Move BUG-1" });
  const from = (await handle.boundingBox())!;
  const to = (await column("Fixed").boundingBox())!;
  await page.mouse.move(from.x + 5, from.y + 5);
  await page.mouse.down();
  await page.mouse.move(to.x + 60, to.y + 120, { steps: 12 });
  await page.mouse.up();
  await expect(column("Fixed")).toContainText("The fee is missing");
  await expect(page.getByText("BUG-1 is now fixed")).toBeVisible();

  await handle.focus();
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100); // the library starts listening for arrows a moment later
  await page.keyboard.press("ArrowLeft");
  await page.waitForTimeout(100);
  await page.keyboard.press("Enter");
  await expect(column("Confirmed")).toContainText("The fee is missing");
  await page.reload();
  await expect(column("Confirmed")).toContainText("The fee is missing");
});
