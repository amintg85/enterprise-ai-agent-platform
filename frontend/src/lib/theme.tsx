import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type ThemePreference = "light" | "dark" | "system";
const KEY = "relayops.theme";

interface ThemeState { preference: ThemePreference; resolved: "light" | "dark"; setPreference: (p: ThemePreference) => void; toggle: () => void }
const ThemeContext = createContext<ThemeState | null>(null);

function systemDark() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreference] = useState<ThemePreference>(() => (localStorage.getItem(KEY) as ThemePreference) || "system");
  const [system, setSystem] = useState<boolean>(systemDark);
  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const listener = () => setSystem(mq.matches);
    mq?.addEventListener("change", listener);
    return () => mq?.removeEventListener("change", listener);
  }, []);
  const resolved = preference === "system" ? (system ? "dark" : "light") : preference;
  useEffect(() => {
    document.documentElement.classList.toggle("dark", resolved === "dark");
    localStorage.setItem(KEY, preference);
  }, [resolved, preference]);
  return (
    <ThemeContext.Provider value={{ preference, resolved, setPreference, toggle: () => setPreference(resolved === "dark" ? "light" : "dark") }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeState {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
