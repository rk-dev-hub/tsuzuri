import {
  BarChart3,
  Building2,
  CalendarDays,
  CalendarRange,
  ClipboardCheck,
  HeartHandshake,
  Home,
  LogOut,
  Menu,
  Moon,
  MoreHorizontal,
  ScrollText,
  Settings2,
  Sun,
  SunMoon,
  Ticket,
  UserCog,
  Users,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { useAuth } from "@/lib/auth";
import { useStore } from "@/lib/store";
import { type ThemeMode, getTheme, setTheme } from "@/lib/theme";
import { TsuzuriLogo } from "../brand";
import { Button, Select, cx } from "../ui";

type Item = { to: string; label: string; icon: ReactNode; admin?: boolean; end?: boolean };

const MAIN: Item[] = [
  { to: "/", label: "ホーム", icon: <Home />, end: true },
  { to: "/reservations", label: "予約", icon: <CalendarDays /> },
  { to: "/customers", label: "顧客", icon: <Users /> },
  { to: "/follow-ups", label: "フォロー", icon: <HeartHandshake /> },
  { to: "/closing", label: "営業終了", icon: <ClipboardCheck /> },
  { to: "/reports", label: "売上レポート", icon: <BarChart3 /> },
];
const ADMIN: Item[] = [
  { to: "/ticket-plans", label: "チケットプラン", icon: <Ticket /> },
  { to: "/staff", label: "スタッフ", icon: <UserCog />, admin: true },
  { to: "/shifts", label: "シフト", icon: <CalendarRange />, admin: true },
  { to: "/stores", label: "店舗", icon: <Building2 />, admin: true },
  { to: "/settings/business", label: "事業者設定", icon: <Settings2 />, admin: true },
  { to: "/audit", label: "操作ログ", icon: <ScrollText />, admin: true },
];

function NavItem({ item, onClick }: { item: Item; onClick?: () => void }) {
  return (
    <NavLink
      to={item.to}
      end={item.end}
      onClick={onClick}
      className={({ isActive }) =>
        cx(
          "flex items-center gap-3 rounded-[10px] px-3 py-2 text-[13.5px] font-medium transition [&_svg]:size-[18px]",
          isActive ? "bg-brand-soft text-brand-strong" : "text-muted hover:bg-surface-2 hover:text-ink",
        )
      }
    >
      {item.icon}
      {item.label}
    </NavLink>
  );
}

function ThemeSwitch() {
  const [mode, setMode] = useState<ThemeMode>(getTheme);
  const next: Record<ThemeMode, ThemeMode> = { system: "light", light: "dark", dark: "system" };
  const label = { system: "テーマ: 自動", light: "テーマ: ライト", dark: "テーマ: ダーク" }[mode];
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      onClick={() => {
        setMode(next[mode]);
        setTheme(next[mode]);
      }}
    >
      {mode === "system" ? <SunMoon className="size-4" /> : mode === "light" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </Button>
  );
}

function StoreSwitcher() {
  const { me } = useAuth();
  const { stores, storeId, setStoreId, store } = useStore();
  if (me?.role !== "admin") {
    return (
      <div className="bg-surface-2 rounded-[10px] px-3 py-2 text-[13px]">
        <span className="text-muted block text-[11px]">店舗</span>
        <span className="font-medium">{store?.name ?? me?.store?.name}</span>
      </div>
    );
  }
  return (
    <label className="block">
      <span className="text-muted mb-1 block px-1 text-[11px]">表示する店舗</span>
      <Select value={storeId ?? ""} onChange={(e) => setStoreId(e.target.value)} aria-label="表示する店舗" className="h-9">
        {stores.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name}
          </option>
        ))}
      </Select>
    </label>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { me, isAdmin, logout } = useAuth();
  return (
    <div className="flex h-full flex-col gap-5 px-3 py-4">
      <div className="px-2 pt-1">
        <TsuzuriLogo className="text-[17px]" />
      </div>
      <StoreSwitcher />
      <nav className="flex flex-col gap-0.5" aria-label="メインメニュー">
        {MAIN.map((item) => (
          <NavItem key={item.to} item={item} onClick={onNavigate} />
        ))}
      </nav>
      <nav className="flex flex-col gap-0.5" aria-label="管理メニュー">
        <p className="text-faint px-3 pb-1 text-[11px] font-semibold tracking-wider">管理</p>
        {ADMIN.filter((i) => !i.admin || isAdmin).map((item) => (
          <NavItem key={item.to} item={item} onClick={onNavigate} />
        ))}
      </nav>
      <div className="border-line mt-auto flex items-center gap-2 border-t pt-3">
        <NavLink to="/settings/account" onClick={onNavigate} className="hover:bg-surface-2 flex min-w-0 flex-1 items-center gap-2.5 rounded-[10px] px-2 py-1.5">
          <span className="bg-brand-soft text-brand-strong grid size-8 shrink-0 place-items-center rounded-full text-[13px] font-semibold">{me?.name.slice(0, 1)}</span>
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-medium">{me?.name}</span>
            <span className="text-muted block text-[11px]">{isAdmin ? "管理者" : "スタッフ"}</span>
          </span>
        </NavLink>
        <ThemeSwitch />
        <Button variant="ghost" size="icon" aria-label="ログアウト" title="ログアウト" onClick={() => void logout()}>
          <LogOut className="size-4" />
        </Button>
      </div>
    </div>
  );
}

const TABS: Item[] = [MAIN[0], MAIN[1], MAIN[2], MAIN[3]];

export function AppShell() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_minmax(0,1fr)]">
      <a href="#main" className="bg-brand sr-only z-50 rounded px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        本文へ移動
      </a>
      <aside className="border-line bg-surface/70 sticky top-0 hidden h-dvh border-r backdrop-blur lg:block">
        <Sidebar />
      </aside>
      <header className="border-line bg-surface/90 sticky top-0 z-30 flex h-14 items-center justify-between border-b px-4 backdrop-blur lg:hidden">
        <Button variant="ghost" size="icon" aria-label="メニューを開く" onClick={() => setOpen(true)}>
          <Menu className="size-5" />
        </Button>
        <TsuzuriLogo className="text-[15px]" />
        <ThemeSwitch />
      </header>
      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-stone-950/40" onClick={() => setOpen(false)} aria-hidden />
          <div className="bg-surface animate-in relative h-full w-72 max-w-[85vw] shadow-[var(--shadow-pop)]">
            <Button variant="ghost" size="icon" className="absolute top-3 right-2" aria-label="メニューを閉じる" onClick={() => setOpen(false)}>
              <X className="size-4" />
            </Button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </div>
        </div>
      ) : null}
      <main id="main" className="mx-auto w-full max-w-[1400px] px-4 pt-5 pb-24 sm:px-6 lg:px-8 lg:pt-7 lg:pb-10">
        <Outlet />
      </main>
      <nav className="border-line bg-surface/95 fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden" aria-label="タブ">
        {TABS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => cx("flex flex-col items-center gap-0.5 py-2 text-[10.5px] font-medium [&_svg]:size-5", isActive ? "text-brand" : "text-muted")}
          >
            {item.icon}
            {item.label}
          </NavLink>
        ))}
        <button onClick={() => setOpen(true)} className="text-muted flex flex-col items-center gap-0.5 py-2 text-[10.5px] font-medium">
          <MoreHorizontal className="size-5" />
          その他
        </button>
      </nav>
    </div>
  );
}
