import { useMutation } from "@tanstack/react-query";
import { KeyRound, LogIn, ShieldCheck } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { AiLabel, TsuzuriLogo, TsuzuriMark } from "@/components/brand";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";

function Stitches() {
  return (
    <svg aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-44 w-full opacity-40" viewBox="0 0 600 180" preserveAspectRatio="none">
      {[0, 1, 2, 3, 4].map((i) => (
        <path
          key={i}
          d={`M-20 ${150 - i * 26} C 140 ${110 - i * 26}, 300 ${190 - i * 26}, 620 ${120 - i * 26}`}
          stroke="white"
          strokeWidth="1.2"
          fill="none"
          strokeDasharray="7 6"
          opacity={1 - i * 0.15}
        />
      ))}
    </svg>
  );
}

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_minmax(28rem,36rem)]">
      <section className="brand-fill relative hidden overflow-hidden lg:flex lg:flex-col lg:justify-between lg:p-12">
        <TsuzuriLogo light className="relative text-lg" />
        <div className="relative max-w-md">
          <p className="text-[32px] leading-snug font-semibold tracking-tight">
            お客様の歩みを、
            <br />
            ひと目で綴る。
          </p>
          <p className="mt-4 text-sm leading-relaxed opacity-85">
            予約・カルテ・回数券をひとつに。来店前には Tsuzuri が前回までの様子と今日気をつけることをまとめ、メモの清書やフォローの連絡文づくりまで手伝います。
          </p>
          <div className="mt-8 max-w-sm rounded-2xl border border-white/20 bg-white/10 p-4 text-[13px] leading-relaxed backdrop-blur-sm">
            <p className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold opacity-90">
              <TsuzuriMark className="size-3.5" />
              来店前ブリーフィング
            </p>
            <p className="opacity-90">前回は 7 日前。背中のトレーニングを希望。腰に既往があるため前屈系は避け、ラットプルから始めましょう。</p>
          </div>
        </div>
        <div aria-hidden className="pointer-events-none absolute -top-28 -right-28 size-96 rounded-full border border-white/15" />
        <div aria-hidden className="pointer-events-none absolute -top-12 -right-12 size-60 rounded-full border border-white/10" />
        <Stitches />
        <p className="relative text-xs opacity-70">来店予約制のスタジオ・ジムのための顧客管理</p>
      </section>
      <main className="flex flex-col items-center justify-center px-4 py-12 sm:px-8">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex flex-col items-center gap-2 lg:hidden">
            <TsuzuriLogo className="text-xl" />
            <p className="text-muted text-sm">お客様の歩みを、ひと目で綴る。</p>
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}

function AuthCard({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <div className="card animate-in p-6 sm:p-7">
      <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
      <p className="text-muted mt-1 mb-6 text-sm">{description}</p>
      {children}
    </div>
  );
}

export function LoginPage() {
  const { me, setMe } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [mfa, setMfa] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const done = (user: Me) => {
    setMe(user);
    navigate(user.must_change_password ? "/change-password" : from, { replace: true });
  };
  const login = useMutation({
    mutationFn: () => api<{ mfa_required: boolean; user: Me | null }>("/auth/login", { json: { email, password } }),
    onSuccess: (data) => (data.mfa_required ? setMfa(true) : data.user && done(data.user)),
  });
  const verify = useMutation({
    mutationFn: () => api<{ user: Me }>("/auth/mfa", { json: { code } }),
    onSuccess: (data) => done(data.user),
  });

  if (me) return <Navigate to={me.must_change_password ? "/change-password" : "/"} replace />;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (mfa) verify.mutate();
    else login.mutate();
  };

  return (
    <AuthLayout>
      {mfa ? (
        <AuthCard title="確認コード" description="認証アプリに表示されている 6 桁のコードを入力してください">
          <form onSubmit={submit} className="flex flex-col gap-4">
            <Field label="確認コード" htmlFor="code">
              <Input id="code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus className="tabular text-center text-lg tracking-[0.4em]" />
            </Field>
            <ErrorNote error={verify.error} />
            <Button type="submit" variant="primary" loading={verify.isPending} disabled={code.length !== 6} icon={<ShieldCheck className="size-4" />}>
              確認してログイン
            </Button>
            <Button variant="ghost" onClick={() => { setMfa(false); setCode(""); }}>
              メールアドレスの入力に戻る
            </Button>
          </form>
        </AuthCard>
      ) : (
        <AuthCard title="ログイン" description="スタッフ用のアカウントでログインします">
          <form onSubmit={submit} className="flex flex-col gap-4">
            <Field label="メールアドレス" htmlFor="email">
              <Input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
            </Field>
            <Field label="パスワード" htmlFor="password">
              <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </Field>
            <ErrorNote error={login.error} />
            <Button type="submit" variant="primary" loading={login.isPending} icon={<LogIn className="size-4" />}>
              ログイン
            </Button>
          </form>
          <p className="text-muted mt-5 text-xs leading-relaxed">アカウントは管理者が発行します。パスワードを忘れたときは管理者に再設定を依頼してください。</p>
        </AuthCard>
      )}
      <div className="mt-6 flex justify-center">
        <AiLabel />
      </div>
    </AuthLayout>
  );
}

export function PasswordForm({ onDone, submitLabel = "変更する" }: { onDone: (me: Me) => void; submitLabel?: string }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const mismatch = confirm.length > 0 && next !== confirm;
  const change = useMutation({
    mutationFn: () => api<Me>("/auth/change-password", { json: { current_password: current, new_password: next } }),
    onSuccess: onDone,
  });
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!mismatch) change.mutate();
      }}
    >
      <Field label="現在のパスワード" htmlFor="current">
        <Input id="current" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
      </Field>
      <Field label="新しいパスワード" htmlFor="next" hint="12 文字以上。推測されにくい文字列にしてください">
        <Input id="next" type="password" autoComplete="new-password" minLength={12} value={next} onChange={(e) => setNext(e.target.value)} required />
      </Field>
      <Field label="新しいパスワード（確認）" htmlFor="confirm" error={mismatch ? "新しいパスワードが一致しません" : null}>
        <Input id="confirm" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
      </Field>
      <ErrorNote error={change.error} />
      <Button type="submit" variant="primary" loading={change.isPending} disabled={mismatch || next.length < 12} icon={<KeyRound className="size-4" />}>
        {submitLabel}
      </Button>
    </form>
  );
}

export function ChangePasswordPage() {
  const { me, setMe, logout } = useAuth();
  const navigate = useNavigate();
  if (!me) return <Navigate to="/login" replace />;
  return (
    <AuthLayout>
      <AuthCard title="パスワードの変更" description={me.must_change_password ? "はじめてのログインです。続ける前に、ご自身だけが知るパスワードに変更してください" : "新しいパスワードを設定します"}>
        <PasswordForm
          submitLabel="変更して始める"
          onDone={(user) => {
            setMe(user);
            navigate("/", { replace: true });
          }}
        />
        <Button variant="ghost" className="mt-2 w-full" onClick={() => void logout()}>
          ログアウト
        </Button>
      </AuthCard>
    </AuthLayout>
  );
}
