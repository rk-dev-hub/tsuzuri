import { clsx } from "clsx";
import { Loader2, X } from "lucide-react";
import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  forwardRef,
  isValidElement,
  useEffect,
  useId,
  useRef,
} from "react";
import { createPortal } from "react-dom";

export const cx = clsx;

type Variant = "primary" | "secondary" | "ghost" | "danger" | "ai";
type Size = "sm" | "md" | "icon";

const VARIANTS: Record<Variant, string> = {
  primary: "brand-fill shadow-sm hover:brightness-110 active:brightness-95",
  secondary: "bg-surface text-ink border border-line hover:bg-surface-2",
  ghost: "text-muted hover:bg-surface-2 hover:text-ink",
  danger: "bg-danger text-white hover:brightness-110",
  ai: "bg-ai-soft text-ai border border-ai-line hover:brightness-[0.98]",
};
const SIZES: Record<Size, string> = {
  sm: "h-8 px-3 text-[13px] gap-1.5 rounded-lg",
  md: "h-10 px-4 text-sm gap-2 rounded-[10px]",
  icon: "size-9 rounded-lg justify-center",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      className={cx(
        "inline-flex shrink-0 items-center font-medium whitespace-nowrap transition disabled:cursor-not-allowed disabled:opacity-55",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cx("card", className)} {...rest}>
      {children}
    </div>
  );
}

export function CardHeader({ title, description, action, icon }: { title: ReactNode; description?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight">
          {icon}
          {title}
        </h2>
        {description ? <p className="text-muted mt-0.5 text-[13px]">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}

type Tone = "neutral" | "brand" | "ai" | "danger" | "warn" | "web" | "muted";
const TONES: Record<Tone, string> = {
  neutral: "bg-surface-2 text-ink border-line",
  brand: "bg-brand-soft text-brand-strong border-transparent",
  ai: "bg-ai-soft text-ai border-ai-line",
  danger: "bg-danger-soft text-danger border-transparent",
  warn: "bg-warn-soft text-warn border-transparent",
  web: "bg-web-soft text-web border-transparent",
  muted: "bg-transparent text-muted border-line",
};

export function Badge({ tone = "neutral", children, className, icon }: { tone?: Tone; children: ReactNode; className?: string; icon?: ReactNode }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11.5px] leading-4 font-medium whitespace-nowrap", TONES[tone], className)}>
      {icon}
      {children}
    </span>
  );
}

// 1 つの入力欄だけを持つ Field は label で包む（複数のボタンなどを含むときは group にする）
function wrapsSingleControl(children: ReactNode): boolean {
  return isValidElement(children) && (children.type === Input || children.type === Select || children.type === Textarea);
}

export function Field({ label, hint, error, children, htmlFor, required }: { label: string; hint?: ReactNode; error?: string | null; children: ReactNode; htmlFor?: string; required?: boolean }) {
  const text = (
    <span className="text-[13px] font-medium">
      {label}
      {required ? <span className="text-danger ml-0.5" aria-hidden>*</span> : null}
    </span>
  );
  const note = error ? <span className="text-danger text-xs" role="alert">{error}</span> : hint ? <span className="text-muted text-xs">{hint}</span> : null;
  if (htmlFor || !wrapsSingleControl(children)) {
    return (
      <div className="flex flex-col gap-1.5" role={htmlFor ? undefined : "group"} aria-label={htmlFor ? undefined : label}>
        {htmlFor ? <label htmlFor={htmlFor}>{text}</label> : text}
        {children}
        {note}
      </div>
    );
  }
  // 入力欄を label で包んで、ラベルと欄を結びつける
  return (
    <label className="flex flex-col gap-1.5">
      {text}
      {children}
      {note}
    </label>
  );
}

const inputBase =
  "rounded-[10px] border border-line bg-surface px-3 text-sm text-ink placeholder:text-faint transition focus:border-brand focus:outline-none focus:ring-3 focus:ring-brand/15 disabled:opacity-60";

/** 幅の指定（w-40 など）があればそれを優先し、なければ全幅にする */
const widthOf = (className?: string) => (className && /(^|\s)(sm:|md:|lg:)?w-/.test(className) ? undefined : "w-full");

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={cx(inputBase, widthOf(className), "h-10", className)} {...rest} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={cx(inputBase, widthOf(className), "min-h-24 py-2 leading-relaxed", className)} {...rest} />;
});

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select({ className, children, ...rest }, ref) {
  return (
    <select ref={ref} className={cx(inputBase, widthOf(className), "h-10 pr-8", className)} {...rest}>
      {children}
    </select>
  );
});

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2.5 text-sm select-none">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cx("relative h-5.5 w-9.5 rounded-full transition", checked ? "bg-brand" : "bg-line")}
      >
        <span className={cx("absolute top-0.5 size-4.5 rounded-full bg-white shadow transition-all", checked ? "left-[18px]" : "left-0.5")} />
      </button>
      {label}
    </label>
  );
}

export function Spinner({ label = "読み込み中" }: { label?: string }) {
  return (
    <div className="text-muted flex items-center justify-center gap-2 py-10 text-sm" role="status">
      <Loader2 className="size-4 animate-spin" aria-hidden />
      {label}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("bg-surface-2 animate-pulse rounded-lg", className)} />;
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      {icon ? <div className="bg-surface-2 text-muted mb-1 grid size-11 place-items-center rounded-full">{icon}</div> : null}
      <p className="text-sm font-medium">{title}</p>
      {children ? <div className="text-muted max-w-sm text-[13px]">{children}</div> : null}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : "うまくいきませんでした";
  return (
    <p className="bg-danger-soft text-danger rounded-lg px-3 py-2 text-[13px]" role="alert">
      {message}
    </p>
  );
}

function useFocusTrap(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const node = ref.current;
    const focusable = () =>
      Array.from(node?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])') ?? []);
    (focusable().find((el) => el.dataset.autofocus !== undefined) ?? focusable()[0] ?? node)?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
      if (event.key === "Tab") {
        const items = focusable();
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [open, onClose]);
  return ref;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const ref = useFocusTrap(open, onClose);
  const titleId = useId();
  if (!open) return null;
  const width = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" }[size];
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6">
      <div className="absolute inset-0 bg-stone-950/40 backdrop-blur-[2px]" onClick={onClose} aria-hidden />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={cx("animate-in bg-surface relative flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl shadow-[var(--shadow-pop)] sm:rounded-2xl", width)}
      >
        <div className="border-line flex items-start justify-between gap-4 border-b px-5 py-4">
          <div className="min-w-0">
            <h2 id={titleId} className="text-base font-semibold tracking-tight">
              {title}
            </h2>
            {description ? <p className="text-muted mt-0.5 text-[13px]">{description}</p> : null}
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="閉じる" className="-mr-2 -mt-1">
            <X className="size-4" />
          </Button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer ? <div className="border-line bg-surface-2/50 flex flex-wrap justify-end gap-2 border-t px-5 py-3">{footer}</div> : null}
      </div>
    </div>,
    document.body,
  );
}

export function Drawer({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode }) {
  const ref = useFocusTrap(open, onClose);
  const titleId = useId();
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-stone-950/30" onClick={onClose} aria-hidden />
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} className="bg-surface relative flex h-full w-full max-w-md flex-col shadow-[var(--shadow-pop)]" style={{ animation: "fade-up .2s ease-out" }}>
        <div className="border-line flex items-center justify-between border-b px-5 py-4">
          <h2 id={titleId} className="text-base font-semibold">
            {title}
          </h2>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="閉じる">
            <X className="size-4" />
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer ? <div className="border-line flex justify-end gap-2 border-t px-5 py-3">{footer}</div> : null}
      </div>
    </div>,
    document.body,
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode; count?: number }[] }) {
  return (
    <div role="tablist" className="border-line flex gap-1 overflow-x-auto border-b">
      {items.map((item) => (
        <button
          key={item.value}
          role="tab"
          aria-selected={value === item.value}
          onClick={() => onChange(item.value)}
          className={cx(
            "-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-sm font-medium whitespace-nowrap transition",
            value === item.value ? "border-brand text-ink" : "text-muted hover:text-ink border-transparent",
          )}
        >
          {item.label}
          {item.count !== undefined ? <span className="bg-surface-2 text-muted rounded-full px-1.5 text-[11px] tabular">{item.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[]; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="bg-surface-2 inline-flex rounded-[10px] p-0.5">
      {items.map((item) => (
        <button
          key={item.value}
          role="radio"
          aria-checked={value === item.value}
          onClick={() => onChange(item.value)}
          className={cx("rounded-lg px-3 py-1.5 text-[13px] font-medium transition", value === item.value ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
        {description ? <p className="text-muted mt-1 text-sm">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
