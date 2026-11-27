import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorNote, Field, Input, PageHeader, Segmented } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { WeeklyHoursEditor, fullWeek } from "@/features/hours";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { getTheme, setTheme, type ThemeMode } from "@/lib/theme";
import type { Me, StaffUser, WeeklyHours } from "@/lib/types";
import { PasswordForm } from "./auth";

function TotpCard() {
  const { me, setMe } = useAuth();
  const toast = useToast();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const start = useMutation({ mutationFn: () => api<{ secret: string; otpauth_uri: string }>("/auth/totp/setup", { method: "POST" }), onSuccess: setSetup });
  const enable = useMutation({
    mutationFn: () => api<Me>("/auth/totp/enable", { json: { code } }),
    onSuccess: (user) => {
      setMe(user);
      setSetup(null);
      setCode("");
      toast.success("2 段階認証を有効にしました");
    },
  });
  const disable = useMutation({
    mutationFn: () => api<Me>("/auth/totp/disable", { json: { password } }),
    onSuccess: (user) => {
      setMe(user);
      setPassword("");
      toast.success("2 段階認証を無効にしました");
    },
  });
  if (!me) return null;
  return (
    <Card>
      <CardHeader
        title="2 段階認証"
        description="管理者アカウントは、ログイン時に認証アプリの 6 桁コードも求めるようにできます"
        action={me.totp_enabled ? <Badge tone="brand" icon={<ShieldCheck className="size-3" />}>有効</Badge> : <Badge tone="muted">未設定</Badge>}
      />
      <div className="px-5 pb-5">
        {me.totp_enabled ? (
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-64">
              <Field label="無効にするにはパスワードを入力">
                <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
              </Field>
            </div>
            <Button variant="danger" onClick={() => disable.mutate()} loading={disable.isPending} disabled={!password}>
              無効にする
            </Button>
          </div>
        ) : setup ? (
          <div className="flex flex-wrap gap-6">
            <div className="rounded-xl bg-white p-3">
              <QRCodeSVG value={setup.otpauth_uri} size={160} />
            </div>
            <div className="flex min-w-60 flex-1 flex-col gap-3">
              <p className="text-[13.5px] leading-relaxed">認証アプリ（Google Authenticator など）で QR コードを読み取り、表示された 6 桁のコードを入力してください。</p>
              <p className="text-muted text-xs">
                読み取れない場合のキー: <code className="bg-surface-2 rounded px-1.5 py-0.5 break-all">{setup.secret}</code>
              </p>
              <div className="flex items-end gap-2">
                <div className="w-40">
                  <Field label="確認コード">
                    <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="tabular tracking-widest" />
                  </Field>
                </div>
                <Button variant="primary" onClick={() => enable.mutate()} loading={enable.isPending} disabled={code.length !== 6}>
                  有効にする
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <Button onClick={() => start.mutate()} loading={start.isPending}>
            設定を始める
          </Button>
        )}
        <div className="mt-3">
          <ErrorNote error={start.error ?? enable.error ?? disable.error} />
        </div>
      </div>
    </Card>
  );
}

function MyShiftCard({ userId }: { userId: string }) {
  const client = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["users", "me-shift"], queryFn: () => api<StaffUser[]>("/users"), select: (users) => users.find((u) => u.id === userId) });
  const [value, setValue] = useState<WeeklyHours | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  if (data && data.id !== loadedId) {
    setLoadedId(data.id);
    setValue(fullWeek(data.weekly_shift));
  }
  const save = useMutation({
    mutationFn: () => api(`/users/${userId}/weekly-shift`, { method: "PUT", json: value }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["users"] });
      toast.success("勤務パターンを保存しました");
    },
  });
  if (!value) return null;
  return (
    <Card>
      <CardHeader title="自分の勤務パターン" description="毎週の基本の勤務時間です。予約の空き枠に使われます" />
      <div className="px-5 pb-5">
        <WeeklyHoursEditor value={value} onChange={setValue} />
        <div className="mt-4 flex justify-end">
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>
            保存
          </Button>
        </div>
        <ErrorNote error={save.error} />
      </div>
    </Card>
  );
}

export default function AccountPage() {
  const { me, setMe, isAdmin } = useAuth();
  const toast = useToast();
  const [theme, setThemeState] = useState<ThemeMode>(getTheme());
  if (!me) return null;
  return (
    <div className="animate-in">
      <PageHeader title="アカウント" description={`${me.name}（${me.email}）`} />
      <div className="grid gap-5 xl:grid-cols-2">
        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader title="表示" />
            <div className="px-5 pb-5">
              <Segmented
                label="テーマ"
                value={theme}
                onChange={(t) => {
                  setTheme(t);
                  setThemeState(t);
                }}
                items={[
                  { value: "system", label: <span className="flex items-center gap-1.5"><Monitor className="size-3.5" />端末に合わせる</span> },
                  { value: "light", label: <span className="flex items-center gap-1.5"><Sun className="size-3.5" />ライト</span> },
                  { value: "dark", label: <span className="flex items-center gap-1.5"><Moon className="size-3.5" />ダーク</span> },
                ]}
              />
            </div>
          </Card>
          <Card>
            <CardHeader title="パスワードの変更" description="変更すると、ほかの端末ではログアウトされます" />
            <div className="px-5 pb-5">
              <PasswordForm
                onDone={(user) => {
                  setMe(user);
                  toast.success("パスワードを変更しました");
                }}
              />
            </div>
          </Card>
        </div>
        <div className="flex flex-col gap-5">
          {isAdmin ? <TotpCard /> : null}
          {me.role === "staff" ? <MyShiftCard userId={me.id} /> : null}
        </div>
      </div>
    </div>
  );
}
