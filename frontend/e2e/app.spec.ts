import { expect, test } from "@playwright/test";
import { PASSWORD, signIn, trackConsoleErrors } from "./helpers";

test("signs in through the login form and lands on a data-backed dashboard", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in to RelayOps" })).toBeVisible();
  await page.getByRole("button", { name: /Admin admin@relayops.dev/ }).click();
  await expect(page.getByLabel("Email")).toHaveValue("admin@relayops.dev");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Good (morning|afternoon|evening), Jordan/ })).toBeVisible();
  const executions = page.locator("div", { has: page.getByText("Executions", { exact: true }) }).getByText(/^\d+$/).first();
  await expect(executions).toBeVisible();
  await expect(page.getByText("Executions per day")).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
});

test("rejects bad credentials with a clear message", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill("demo@relayops.dev");
  await page.getByLabel("Password").fill("not-the-password-1");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Invalid email or password");
});

test("every section renders without client errors", async ({ page, request }) => {
  const errors = trackConsoleErrors(page);
  await signIn(page, request);
  const pages: [string, RegExp][] = [["/", /Good (morning|afternoon|evening)/], ["/analytics", /^Analytics$/], ["/workflows", /^Workflows$/],
    ["/agents", /^AI agents$/], ["/knowledge", /^Knowledge base$/], ["/executions", /^Executions$/], ["/approvals", /^Approvals$/],
    ["/audit", /^Audit log$/], ["/team", /^Team & access$/], ["/settings", /^Settings$/]];
  for (const [path, heading] of pages) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(page.getByText("Loading…")).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

test("runs the support triage workflow end to end with a human approval", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/workflows");
  await page.getByRole("link", { name: /Customer Support Triage/ }).click();
  await expect(page.getByLabel("Workflow name")).toHaveValue("Customer Support Triage");
  await page.getByRole("button", { name: "Test run" }).click();
  await page.getByLabel("Input message").fill("Please refund the $1,240 duplicate charge on invoice INV-2291 and email jane@acme.example");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(/\/executions\/\d+/);
  await expect(page.getByText("Awaiting approval").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Proposed reply")).toBeVisible();
  await page.getByLabel("Reviewer comment").fill("Amount verified against invoice");
  await page.getByRole("button", { name: "Approve and resume" }).click();
  await expect(page.getByText("Final output", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Customer Support Triage");
  await expect(page.getByText("Completed").first()).toBeVisible();
  await expect(page.getByText(/Path: Ticket received → .* → Send reply/)).toBeVisible();
});

test("builds a workflow by drag and drop, connects it, saves and validates", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/workflows");
  await page.getByRole("button", { name: "New workflow" }).click();
  const name = `E2E flow ${Date.now()}`;
  await page.getByRole("dialog").getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Create and open builder" }).click();
  await expect(page.getByLabel("Workflow name")).toHaveValue(name);

  const canvas = page.locator(".react-flow__pane");
  await page.getByRole("button", { name: /AI agent Calls an LLM agent/ }).dragTo(canvas, { targetPosition: { x: 320, y: 160 } });
  const agentNode = page.locator(".react-flow__node-agent");
  await expect(agentNode).toHaveCount(1);
  await agentNode.click();
  await page.getByRole("combobox").filter({ hasText: "Select an agent" }).selectOption({ label: "Triage Classifier (claude-haiku-5-5)" });
  await expect(agentNode).toContainText("Triage Classifier");

  const connect = async (from: string, to: string) => {
    await page.locator(`.react-flow__node[data-id="${from}"] .react-flow__handle.source`).first().dragTo(
      page.locator(`.react-flow__node[data-id="${to}"] .react-flow__handle.target`));
  };
  const agentId = await agentNode.getAttribute("data-id");
  await connect("trigger", agentId!);
  await connect(agentId!, "output");
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);

  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(/Saved "E2E flow/)).toBeVisible();
  await page.locator(".react-flow__pane").click({ position: { x: 40, y: 40 } });
  await expect(page.getByText("Ready to run (as of last save)")).toBeVisible();
});

test("viewer role is read-only across the console", async ({ page, request }) => {
  await signIn(page, request, "viewer@relayops.dev");
  await page.goto("/agents");
  await expect(page.getByRole("heading", { name: "AI agents" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New agent" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Audit log" })).toHaveCount(0);
  await page.goto("/workflows");
  await page.getByRole("link", { name: /Incident Briefing/ }).click();
  await expect(page.getByText("Read-only")).toBeVisible();
  await expect(page.getByRole("button", { name: "Test run" })).toHaveCount(0);
});

test("knowledge retrieval ranks the relevant policy first", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/knowledge");
  await page.getByLabel("Search query").fill("who approves refunds of 500 dollars or more");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText(/#1 · Refund & Credit Policy/)).toBeVisible();
});

test("theme toggle switches between light and dark", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/settings");
  await page.getByRole("button", { name: "Dark", exact: true }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Light", exact: true }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});

test("another tenant sees none of Meridian's data", async ({ page, request }) => {
  await signIn(page, request, "owner@halcyon.example");
  await page.goto("/workflows");
  await expect(page.getByText("No workflows yet")).toBeVisible();
  await page.goto("/agents");
  await expect(page.getByText("Clinical Intake Classifier")).toBeVisible();
  await expect(page.getByText("Triage Classifier", { exact: true })).toHaveCount(0);
  const response = await page.request.get("/api/workflows/1", { headers: { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("relayops.token"))}` } });
  expect(response.status()).toBe(404);
  void PASSWORD;
});
