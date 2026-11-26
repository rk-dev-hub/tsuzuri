import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Pencil, Plus, ShieldCheck, Users } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Dialog, Empty, ErrorNote, Field, Input, PageHeader, Select, Skeleton, Switch } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateTime } from "@/lib/format";
import { useStore } from "@/lib/store";
import type { Role, StaffUser } from "@/lib/types";

/** 推測されにくい初期パスワード（紛らわしい文字を除く） */
function generatePassword(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  const bytes = crypto.getRandomValues(new Uint32Array(16));
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
}

type Form = { name: string; email: string; password: string; role: Role; store_id: string; web_bookable: boolean };

function UserDialog({ target, onClose }: { target: StaffUser | "new" | null; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const { stores, store } = useStore();
  const editing = target && target !== "new" ? target : null;
  const [form, setForm] = useState<Form | null>(null);
  const [lastKey, setLastKey] = useState<string | null>(null);
  const key = target === null ? null : editing ? editing.id : "new";
  if (key !== lastKey) {
    setLastKey(key);
    setForm(editing ? { name: editing.name, email: editing.email, password: "", role: editing.role, store_id: editing.store_id ?? "", web_bookable: editing.web_bookable } : { name: "", email: "", password: generatePassword(), role: "staff", store_id: store?.id ?? "", web_bookable: true });
  }
  const save = useMutation({
    mutationFn: () => {
      const f = form!;
      const body = { name: f.name.trim(), email: f.email.trim(), role: f.role, store_id: f.role === "staff" ? f.store_id : null, web_bookable: f.role === "staff" && f.web_bookable };
      return editing ? api(`/users/${editing.id}`, { method: "PATCH", json: body }) : api("/users", { json: { ...body, password: f.password } });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["users"] });
      toast.success(editing ? "スタッフ情報を更新しました" : "スタッフを追加しました。初回ログイン時にパスワードの変更を求めます");
      onClose();
    },
  });
  if (!form) return null;
  return (
    <Dialog
      open={target !== null}
      onClose={onClose}
      title={editing ? "スタッフを編集" : "スタッフを追加"}
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending} disabled={!form.name.trim() || !form.email.trim() || (form.role === "staff" && !form.store_id)}>
            保存
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="名前" required>
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} maxLength={100} />
        </Field>
        <Field label="メールアドレス" required>
          <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="off" />
        </Field>
        <Field label="権限">
          <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            <option value="staff">スタッフ（所属店舗だけ）</option>
            <option value="admin">管理者（全店舗・設定）</option>
          </Select>
        </Field>
        {form.role === "staff" ? (
          <Field label="所属店舗" required>
            <Select value={form.store_id} onChange={(e) => setForm({ ...form, store_id: e.target.value })}>
              <option value="">選んでください</option>
              {stores.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {!editing ? (
          <div className="sm:col-span-2">
            <Field label="初期パスワード" hint="本人に安全な方法で伝えてください。初回ログイン時に変更してもらいます（12 文字以上）">
              <div className="flex gap-2">
                <Input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="tabular font-mono" autoComplete="new-password" />
                <Button onClick={() => setForm({ ...form, password: generatePassword() })}>作り直す</Button>
              </div>
            </Field>
          </div>
        ) : null}
        {form.role === "staff" ? (
          <div className="sm:col-span-2">
            <Switch checked={form.web_bookable} onChange={(v) => setForm({ ...form, web_bookable: v })} label="予約アプリで担当として選べる" />
          </div>
        ) : null}
      </div>
      <div className="mt-3">
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}

function ResetDialog({ user, onClose }: { user: StaffUser | null; onClose: () => void }) {
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [lastId, setLastId] = useState<string | null>(null);
  if ((user?.id ?? null) !== lastId) {
    setLastId(user?.id ?? null);
    setPassword(generatePassword());
  }
  const reset = useMutation({
    mutationFn: () => api(`/users/${user!.id}/reset-password`, { json: { new_password: password } }),
    onSuccess: () => {
      toast.success("パスワードを再設定しました。ログイン中の端末はログアウトされます");
      onClose();
    },
  });
  return (
    <Dialog
      open={!!user}
      onClose={onClose}
      size="sm"
      title="パスワードを再設定"
      description={user ? `${user.name} さんの次回ログイン時に、新しいパスワードへの変更を求めます。2 段階認証も解除されます。` : undefined}
      footer={
        <>
          <Button onClick={onClose}>やめる</Button>
          <Button variant="danger" onClick={() => reset.mutate()} loading={reset.isPending}>
            再設定する
          </Button>
        </>
      }
    >
      <Field label="仮パスワード">
        <Input value={password} onChange={(e) => setPassword(e.target.value)} className="font-mono" autoComplete="new-password" />
      </Field>
      <div className="mt-3">
        <ErrorNote error={reset.error} />
      </div>
    </Dialog>
  );
}

export default function StaffPage() {
  const { me } = useAuth();
  const { stores } = useStore();
  const client = useQueryClient();
  const toast = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [target, setTarget] = useState<StaffUser | "new" | null>(null);
  const [resetting, setResetting] = useState<StaffUser | null>(null);
  const { data, isPending } = useQuery({ queryKey: ["users", "all", showInactive], queryFn: () => api<StaffUser[]>(`/users${qs({ include_inactive: showInactive })}`) });
  const toggle = useMutation({
    mutationFn: (u: StaffUser) => api(`/users/${u.id}`, { method: "PATCH", json: { is_active: !u.is_active } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["users"] }),
    onError: toast.error,
  });
  const storeName = (id: string | null) => stores.find((s) => s.id === id)?.name ?? "全店舗";
  return (
    <div className="animate-in">
      <PageHeader
        title="スタッフ"
        description="ログインできる人と権限を管理します。"
        actions={
          <>
            <Switch checked={showInactive} onChange={setShowInactive} label="無効も表示" />
            <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setTarget("new")}>
              スタッフを追加
            </Button>
          </>
        }
      />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : !data?.length ? (
        <Empty icon={<Users className="size-5" />} title="スタッフがいません" />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr className="text-muted border-line border-b text-left text-xs">
                <th className="px-5 py-3 font-medium">名前</th>
                <th className="px-3 py-3 font-medium">所属</th>
                <th className="px-3 py-3 font-medium">状態</th>
                <th className="px-3 py-3 font-medium">最終ログイン</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody>
              {data.map((u) => (
                <tr key={u.id} className={`border-line border-b last:border-0 ${u.is_active ? "" : "opacity-60"}`}>
                  <td className="px-5 py-3">
                    <p className="font-medium">
                      {u.name}
                      {u.id === me?.id ? <span className="text-muted ml-1.5 text-xs">（あなた）</span> : null}
                    </p>
                    <p className="text-muted text-xs">{u.email}</p>
                  </td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {u.role === "admin" ? <Badge tone="ai">管理者</Badge> : null}
                      <span>{storeName(u.store_id)}</span>
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap gap-1">
                      {!u.is_active ? <Badge tone="muted">無効</Badge> : null}
                      {u.must_change_password ? <Badge tone="warn">初回ログイン待ち</Badge> : null}
                      {u.totp_enabled ? (
                        <Badge tone="brand" icon={<ShieldCheck className="size-3" />}>
                          2段階認証
                        </Badge>
                      ) : null}
                      {u.role === "staff" && u.web_bookable ? <Badge tone="web">Web 指名可</Badge> : null}
                    </div>
                  </td>
                  <td className="text-muted tabular px-3 py-3 text-xs">{u.last_login_at ? dateTime(u.last_login_at) : "—"}</td>
                  <td className="px-5 py-3">
                    <div className="flex justify-end gap-1">
                      <Button variant="ghost" size="sm" icon={<KeyRound className="size-3.5" />} onClick={() => setResetting(u)}>
                        パスワード
                      </Button>
                      {u.id !== me?.id ? (
                        <Button variant="ghost" size="sm" onClick={async () => {
                          if (!u.is_active || (await toast.confirm({ title: `${u.name} さんを無効にしますか？`, body: "ログインできなくなります。担当していた予約や記録は残ります。", confirmLabel: "無効にする", danger: true }))) toggle.mutate(u);
                        }}>
                          {u.is_active ? "無効にする" : "有効に戻す"}
                        </Button>
                      ) : null}
                      <Button size="sm" icon={<Pencil className="size-3.5" />} onClick={() => setTarget(u)}>
                        編集
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <UserDialog target={target} onClose={() => setTarget(null)} />
      <ResetDialog user={resetting} onClose={() => setResetting(null)} />
    </div>
  );
}
