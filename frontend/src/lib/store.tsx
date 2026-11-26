import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth";
import type { Store } from "./types";

const KEY = "tsuzuri.store";

interface StoreCtx {
  stores: Store[];
  store: Store | null;
  storeId: string | null;
  setStoreId: (id: string) => void;
}

const StoreContext = createContext<StoreCtx | null>(null);

function remembered(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const { data: stores = [] } = useQuery({
    queryKey: ["stores"],
    queryFn: () => api<Store[]>("/stores"),
    enabled: !!me && !me.must_change_password,
    staleTime: 5 * 60_000,
  });
  const [chosen, setChosen] = useState<string | null>(remembered);
  const storeId = me?.role === "staff" ? (me.store?.id ?? null) : (stores.find((s) => s.id === chosen)?.id ?? stores[0]?.id ?? null);
  useEffect(() => {
    if (storeId && me?.role === "admin") {
      try {
        localStorage.setItem(KEY, storeId);
      } catch {
        /* 保存できなくても動く */
      }
    }
  }, [storeId, me?.role]);
  const value = useMemo<StoreCtx>(
    () => ({ stores, storeId, store: stores.find((s) => s.id === storeId) ?? null, setStoreId: setChosen }),
    [stores, storeId],
  );
  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore(): StoreCtx {
  const ctx = useContext(StoreContext);
  if (!ctx) throw new Error("StoreProvider がありません");
  return ctx;
}

/** 店舗が決まるまでの間は描画しない画面用 */
export function useStoreId(): string {
  const { storeId } = useStore();
  return storeId ?? "";
}
