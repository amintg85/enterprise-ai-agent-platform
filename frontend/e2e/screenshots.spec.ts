import { test } from "@playwright/test";
import { signIn } from "./helpers";

// Captures the portfolio screenshots in docs/screenshots. Run: npx playwright test --project=screenshots
const OUT = "../docs/screenshots";
const shots: [string, string, (p: import("@playwright/test").Page) => Promise<void>][] = [
  ["01-dashboard", "/", async (p) => { await p.getByText("Executions per day").waitFor(); await p.waitForTimeout(900); }],
  ["02-workflow-builder", "/workflows/1", async (p) => { await p.locator(".react-flow__node").first().waitFor(); await p.waitForTimeout(600); await p.locator('.react-flow__node[data-id="review"]').click(); }],
  ["03-execution-trace", "/executions", async (p) => { await p.getByRole("link", { name: "Customer Support Triage" }).first().click(); await p.getByText("Step trace").waitFor(); await p.waitForTimeout(800); }],
  ["04-approvals", "/approvals", async (p) => { await p.getByText("Proposed reply").first().waitFor(); }],
  ["05-analytics", "/analytics", async (p) => { await p.getByText("Agent performance").waitFor(); await p.waitForTimeout(900); }],
  ["06-agents", "/agents", async (p) => { await p.getByText("Compliance Reviewer").waitFor(); }],
  ["07-knowledge-base", "/knowledge", async (p) => { await p.getByRole("button", { name: "Search", exact: true }).click(); await p.getByText(/#1 ·/).waitFor(); }],
  ["08-team-access", "/team", async (p) => { await p.getByText("Role permissions").waitFor(); }],
];

for (const [name, path, ready] of shots) {
  test(`screenshot ${name}`, async ({ page, request }) => {
    await signIn(page, request);
    await page.addInitScript(() => localStorage.setItem("relayops.theme", "light"));
    await page.goto(path);
    await ready(page);
    if (name === "03-execution-trace") {
      await page.getByText("Step trace", { exact: true }).evaluate(el => el.scrollIntoView({ block: "center" }));
    }
    await page.screenshot({ path: `${OUT}/${name}.png` });
  });
}

test("screenshot dashboard dark", async ({ page, request }) => {
  await signIn(page, request);
  await page.addInitScript(() => localStorage.setItem("relayops.theme", "dark"));
  await page.goto("/");
  await page.getByText("Executions per day").waitFor();
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${OUT}/09-dashboard-dark.png` });
});

test("screenshot builder dark", async ({ page, request }) => {
  await signIn(page, request);
  await page.addInitScript(() => localStorage.setItem("relayops.theme", "dark"));
  await page.goto("/workflows/2");
  await page.locator(".react-flow__node").first().waitFor();
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/10-builder-dark.png` });
});

test("screenshot login", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Sign in to RelayOps").waitFor();
  await page.screenshot({ path: `${OUT}/00-login.png` });
});
