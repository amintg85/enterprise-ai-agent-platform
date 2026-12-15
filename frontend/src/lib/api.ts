const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";
const TOKEN_KEY = "relayops.token";

export class ApiError extends Error {
  status: number;
  issues: string[];
  constructor(status: number, message: string, issues: string[] = []) {
    super(message);
    this.status = status;
    this.issues = issues;
  }
}

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

function messageFrom(body: unknown, fallback: string): { message: string; issues: string[] } {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return { message: detail, issues: [] };
    if (detail && typeof detail === "object" && "message" in detail) {
      const d = detail as { message: string; issues?: string[] };
      return { message: d.message, issues: d.issues ?? [] };
    }
  }
  return { message: fallback, issues: [] };
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, "Cannot reach the RelayOps API. Is the backend running?");
  }
  if (response.status === 401 && token) {
    tokenStore.clear();
    window.dispatchEvent(new Event("relayops:unauthorized"));
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const { message, issues } = messageFrom(data, response.statusText || "Request failed");
    throw new ApiError(response.status, message, issues);
  }
  return data as T;
}
