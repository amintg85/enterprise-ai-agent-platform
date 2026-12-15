import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const PASSWORD = "RelayOps-demo-2026";
const tokens = new Map<string, string>();

/** Sign in through the API once per user and reuse the token (keeps us under the login rate limit). */
export async function signIn(page: Page, request: APIRequestContext, email = "demo@relayops.dev") {
  if (!tokens.has(email)) {
    const response = await request.post("/api/auth/login", { data: { email, password: PASSWORD } });
    expect(response.ok()).toBeTruthy();
    tokens.set(email, (await response.json()).access_token);
  }
  const token = tokens.get(email)!;
  await page.addInitScript((t) => localStorage.setItem("relayops.token", t), token);
}

export function trackConsoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}
