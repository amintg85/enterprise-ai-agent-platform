import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, tokenStore } from "./api";
import type { Session } from "./types";

interface AuthState {
  session: Session | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (body: { name: string; email: string; password: string; organization_name: string }) => Promise<void>;
  logout: () => void;
  refresh: () => Promise<void>;
  can: (permission: string) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) { setReady(true); return; }
    try {
      const me = await api<Session>("/auth/me");
      setSession({ ...me, access_token: tokenStore.get() ?? me.access_token });
    } catch {
      tokenStore.clear();
      setSession(null);
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const onUnauthorized = () => setSession(null);
    window.addEventListener("relayops:unauthorized", onUnauthorized);
    return () => window.removeEventListener("relayops:unauthorized", onUnauthorized);
  }, [refresh]);

  const value = useMemo<AuthState>(() => ({
    session,
    ready,
    refresh,
    login: async (email, password) => {
      const s = await api<Session>("/auth/login", { method: "POST", json: { email, password } });
      tokenStore.set(s.access_token);
      setSession(s);
    },
    register: async (body) => {
      const s = await api<Session>("/auth/register", { method: "POST", json: body });
      tokenStore.set(s.access_token);
      setSession(s);
    },
    logout: () => { tokenStore.clear(); setSession(null); },
    can: (permission) => Boolean(session?.permissions.includes(permission)),
  }), [session, ready, refresh]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
