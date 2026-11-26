import { cx } from "./ui";

/** 糸で綴じたような 3 本の破線。Tsuzuri のしるし。 */
export function TsuzuriMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" className={cx("size-4", className)} aria-hidden>
      <path d="M5 7h14M5 12h14M5 17h9" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeDasharray="2.6 2.2" />
    </svg>
  );
}

export function TsuzuriLogo({ className, light }: { className?: string; light?: boolean }) {
  return (
    <span className={cx("inline-flex items-center gap-2.5 font-semibold tracking-tight", className)}>
      <span className={cx("logo-badge grid size-8 place-items-center rounded-[10px] text-white shadow-sm", light ? "bg-white/15" : "brand-fill")}>
        <TsuzuriMark className="size-[18px]" />
      </span>
      <span>Tsuzuri</span>
    </span>
  );
}

/** AI（Tsuzuri）の出力に付けるラベル */
export function AiLabel({ source, className }: { source?: "ai" | "template"; className?: string }) {
  return (
    <span className={cx("text-ai inline-flex items-center gap-1.5 text-[12px] font-semibold", className)}>
      <span className="bg-ai/15 grid size-5 place-items-center rounded-md">
        <TsuzuriMark className="size-3.5" />
      </span>
      Tsuzuri
      {source === "template" ? <span className="text-muted font-normal">・テンプレート（AI 未設定）</span> : null}
    </span>
  );
}
