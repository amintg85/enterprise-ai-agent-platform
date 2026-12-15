import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../lib/auth";
import { ThemeProvider } from "../lib/theme";
import LoginPage from "./Login";

function renderLogin(demo: boolean) {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ status: "ok", demo }), { status: 200 }));
  render(<ThemeProvider><AuthProvider><LoginPage /></AuthProvider></ThemeProvider>);
}

describe("login page", () => {
  it("offers demo accounts only when the backend is in demo mode", async () => {
    renderLogin(true);
    expect(await screen.findByText(/Demo accounts/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Viewer/ })).toBeInTheDocument();
  });

  it("hides demo credentials in non-demo deployments", async () => {
    renderLogin(false);
    await waitFor(() => expect(screen.getByLabelText("Email")).toHaveValue(""));
    expect(screen.queryByText(/Demo accounts/)).not.toBeInTheDocument();
  });
});
