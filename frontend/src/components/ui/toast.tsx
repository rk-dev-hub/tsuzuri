import { CheckCircle2, CircleAlert, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";
import { Button, Dialog, cx } from ".";

type ToastItem = { id: number; tone: "success" | "error"; message: string };
type ConfirmState = { title: string; body?: ReactNode; confirmLabel: string; danger?: boolean; resolve: (ok: boolean) => void } | null;

interface Ctx {
  success: (message: string) => void;
  error: (error: unknown) => void;
  confirm: (options: { title: string; body?: ReactNode; confirmLabel?: string; danger?: boolean }) => Promise<boolean>;
}

const ToastContext = createContext<Ctx | null>(null);
let seq = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const [confirmState, setConfirmState] = useState<ConfirmState>(null);
  const push = useCallback((tone: ToastItem["tone"], message: string) => {
    const id = ++seq;
    setItems((list) => [...list.slice(-3), { id, tone, message }]);
    setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), tone === "error" ? 6000 : 3500);
  }, []);
  const value = useMemo<Ctx>(
    () => ({
      success: (message) => push("success", message),
      error: (error) => push("error", error instanceof Error ? error.message : String(error)),
      confirm: ({ title, body, confirmLabel = "実行する", danger }) =>
        new Promise<boolean>((resolve) => setConfirmState({ title, body, confirmLabel, danger, resolve })),
    }),
    [push],
  );
  const close = (ok: boolean) => {
    confirmState?.resolve(ok);
    setConfirmState(null);
  };
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] flex flex-col items-center gap-2 px-4 lg:bottom-6">
        {items.map((t) => (
          <div
            key={t.id}
            className={cx(
              "animate-in pointer-events-auto flex max-w-md items-start gap-2.5 rounded-xl px-4 py-3 text-sm shadow-[var(--shadow-pop)]",
              t.tone === "success" ? "bg-ink text-canvas" : "bg-danger text-white",
            )}
            role={t.tone === "error" ? "alert" : "status"}
          >
            {t.tone === "success" ? <CheckCircle2 className="mt-px size-4 shrink-0" /> : <CircleAlert className="mt-px size-4 shrink-0" />}
            <span className="leading-snug">{t.message}</span>
            <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => setItems((l) => l.filter((x) => x.id !== t.id))} aria-label="閉じる">
              <X className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
      <Dialog
        open={!!confirmState}
        onClose={() => close(false)}
        title={confirmState?.title ?? ""}
        size="sm"
        footer={
          <>
            <Button onClick={() => close(false)}>やめる</Button>
            <Button variant={confirmState?.danger ? "danger" : "primary"} onClick={() => close(true)} data-autofocus>
              {confirmState?.confirmLabel}
            </Button>
          </>
        }
      >
        <div className="text-muted text-sm leading-relaxed">{confirmState?.body}</div>
      </Dialog>
    </ToastContext.Provider>
  );
}

export function useToast(): Ctx {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("ToastProvider がありません");
  return ctx;
}
