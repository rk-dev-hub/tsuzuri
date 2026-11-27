import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo } from "react";
import { ApiError, api, setUnauthorizedHandler } from "./api";
import type { Me } from "./types";

interface AuthCtx {
  me: Me | null;
  loading: boolean;
  isAdmin: boolean;
  refresh: () => Promise<unknown>;
  setMe: (me: Me | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
  const setMe = useCallback((me: Me | null) => client.setQueryData(["me"], me), [client]);
  useEffect(() => {
    setUnauthorizedHandler(() => {
      client.clear();
      client.setQueryData(["me"], null);
    });
  }, [client]);
  const value = useMemo<AuthCtx>(
    () => ({
      me: query.data ?? null,
      loading: query.isPending,
      isAdmin: query.data?.role === "admin",
      refresh: () => query.refetch(),
      setMe,
      logout: async () => {
        await api("/auth/logout", { method: "POST" }).catch(() => undefined);
        client.clear();
        client.setQueryData(["me"], null);
      },
    }),
    [query, setMe, client],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthCtx {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("AuthProvider がありません");
  return ctx;
}
