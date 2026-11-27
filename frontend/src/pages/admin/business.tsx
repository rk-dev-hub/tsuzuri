import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, ImagePlus, RotateCcw, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Badge, Button, Card, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, Skeleton, Tabs, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import type { BusinessSettings, MailTemplate } from "@/lib/types";

type Draft = { subject: string; body: string };

function BrandingCard({ settings }: { settings: BusinessSettings }) {
  const client = useQueryClient();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const done = (data: BusinessSettings, message: string) => {
    client.setQueryData(["business-settings"], data);
    toast.success(message);
  };
  const upload = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.append("file", file);
      return api<BusinessSettings>("/business-settings/icon", { method: "PUT", body });
    },
    onSuccess: (data) => done(data, "アイコンを更新しました"),
    onError: toast.error,
  });
  const remove = useMutation({
    mutationFn: () => api<BusinessSettings>("/business-settings/icon", { method: "DELETE" }),
    onSuccess: (data) => done(data, "アイコンを削除しました"),
    onError: toast.error,
  });
  return (
    <div className="flex items-center gap-4">
      {settings.has_icon ? (
        <img src={`/api/customer/branding/icon?v=${settings.icon_version}`} alt="現在のアイコン" className="border-line size-16 rounded-2xl border object-cover" />
      ) : (
        <span className="brand-fill grid size-16 place-items-center rounded-2xl text-2xl font-semibold">{settings.effective_business_name.slice(0, 1)}</span>
      )}
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={<ImagePlus className="size-4" />} onClick={() => input.current?.click()} loading={upload.isPending}>
            画像を選ぶ
          </Button>
          {settings.has_icon ? (
            <Button size="sm" variant="ghost" icon={<Trash2 className="size-4" />} onClick={() => remove.mutate()} loading={remove.isPending}>
              削除
            </Button>
          ) : null}
        </div>
        <p className="text-muted text-xs">PNG・JPEG・WebP、200KB まで。正方形がおすすめです（256px に縮小して保存します）</p>
      </div>
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          if (file.size > 200 * 1024) {
            toast.error("200KB 以下の画像を選んでください");
            return;
          }
          upload.mutate(file);
        }}
      />
    </div>
  );
}

function TemplateEditor({ template, draft, onChange }: { template: MailTemplate; draft: Draft; onChange: (d: Draft) => void }) {
  const [preview, setPreview] = useState<{ subject: string; body: string } | null>(null);
  const show = useMutation({
    mutationFn: () => api<{ subject: string; body: string }>("/business-settings/preview", { json: { kind: template.key, ...draft } }),
    onSuccess: setPreview,
  });
  const body = useRef<HTMLTextAreaElement>(null);
  const insert = (name: string) => {
    const el = body.current;
    const token = `{${name}}`;
    if (!el) return onChange({ ...draft, body: draft.body + token });
    const start = el.selectionStart;
    const next = draft.body.slice(0, start) + token + draft.body.slice(el.selectionEnd);
    onChange({ ...draft, body: next });
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  };
  const changed = draft.subject !== template.default_subject || draft.body !== template.default_body;
  return (
    <div className="flex flex-col gap-4">
      <Field label="件名">
        <Input value={draft.subject} onChange={(e) => onChange({ ...draft, subject: e.target.value })} maxLength={200} />
      </Field>
      <Field label="本文">
        <Textarea ref={body} value={draft.body} onChange={(e) => onChange({ ...draft, body: e.target.value })} maxLength={5000} className="min-h-64 font-mono text-[13px]" />
      </Field>
      <div>
        <p className="text-muted mb-1.5 text-xs">差し込み項目（クリックでカーソル位置に入れます）</p>
        <div className="flex flex-wrap gap-1.5">
          {template.placeholders.map((p) => (
            <button key={p.name} onClick={() => insert(p.name)} className="border-line hover:border-brand rounded-lg border px-2 py-1 text-xs" title={p.description}>
              <code className="text-brand-strong">{`{${p.name}}`}</code>
              <span className="text-muted ml-1">{p.description}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="ghost" size="sm" icon={<RotateCcw className="size-3.5" />} disabled={!changed} onClick={() => onChange({ subject: template.default_subject, body: template.default_body })}>
          標準の文面に戻す
        </Button>
        <Button size="sm" icon={<Eye className="size-3.5" />} onClick={() => show.mutate()} loading={show.isPending}>
          プレビュー
        </Button>
      </div>
      <ErrorNote error={show.error} />
      <Dialog open={!!preview} onClose={() => setPreview(null)} title="プレビュー" description="サンプルの値を差し込んだ表示です" size="lg">
        {preview ? (
          <div className="border-line rounded-xl border">
            <p className="border-line border-b px-4 py-3 text-sm font-semibold">{preview.subject}</p>
            <pre className="px-4 py-3 font-sans text-[13.5px] leading-relaxed whitespace-pre-wrap">{preview.body}</pre>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}

export default function BusinessPage() {
  const client = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["business-settings"], queryFn: () => api<BusinessSettings>("/business-settings") });
  const [form, setForm] = useState<{ business_name: string; mail_from_name: string; mail_reply_to: string } | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [tab, setTab] = useState("");
  const [loaded, setLoaded] = useState<BusinessSettings | null>(null);
  if (data && data !== loaded) {
    setLoaded(data);
    setForm({ business_name: data.business_name ?? "", mail_from_name: data.mail_from_name ?? "", mail_reply_to: data.mail_reply_to ?? "" });
    setDrafts(Object.fromEntries(data.templates.map((t) => [t.key, { subject: t.subject, body: t.body }])));
    if (!tab) setTab(data.templates[0]?.key ?? "");
  }
  const save = useMutation({
    mutationFn: () => {
      const mail_templates = Object.fromEntries(
        data!.templates.map((t) => {
          const d = drafts[t.key];
          const isDefault = d.subject === t.default_subject && d.body === t.default_body;
          return [t.key, isDefault ? null : d];
        }),
      );
      return api<BusinessSettings>("/business-settings", { method: "PUT", json: { business_name: form!.business_name || null, mail_from_name: form!.mail_from_name || null, mail_reply_to: form!.mail_reply_to || null, mail_templates } });
    },
    onSuccess: (saved) => {
      client.setQueryData(["business-settings"], saved);
      toast.success("事業者設定を保存しました");
    },
  });
  if (!data || !form) return <Skeleton className="h-96" />;
  const current = data.templates.find((t) => t.key === tab);

  return (
    <div className="animate-in">
      <PageHeader
        title="事業者設定"
        description="予約アプリに表示する名前・アイコンと、お客様に届くメールの文面を設定します。"
        actions={
          <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>
            保存
          </Button>
        }
      />
      <ErrorNote error={save.error} />
      <div className="grid gap-5 xl:grid-cols-[380px_1fr]">
        <div className="flex flex-col gap-5">
          <Card>
            <CardHeader title="予約アプリでの表示" />
            <div className="flex flex-col gap-4 px-5 pb-5">
              <BrandingCard settings={data} />
              <Field label="事業者名" hint={`空欄なら「${data.effective_business_name}」と表示します`}>
                <Input value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} maxLength={100} />
              </Field>
            </div>
          </Card>
          <Card>
            <CardHeader title="メールの差出人" />
            <div className="flex flex-col gap-4 px-5 pb-5">
              <Field label="差出人名" hint={`送信元アドレス: ${data.sender_address}`}>
                <Input value={form.mail_from_name} onChange={(e) => setForm({ ...form, mail_from_name: e.target.value })} maxLength={100} placeholder={data.effective_business_name} />
              </Field>
              <Field label="返信先アドレス" hint="お客様が返信したときの宛先。空欄なら設定しません">
                <Input type="email" value={form.mail_reply_to} onChange={(e) => setForm({ ...form, mail_reply_to: e.target.value })} />
              </Field>
            </div>
          </Card>
        </div>
        <Card>
          <CardHeader title="メールの文面" description="予約アプリから送られるメールです" />
          <div className="px-5">
            <Tabs
              value={tab}
              onChange={setTab}
              items={data.templates.map((t) => {
                const d = drafts[t.key];
                const custom = d && (d.subject !== t.default_subject || d.body !== t.default_body);
                return { value: t.key, label: custom ? <span className="flex items-center gap-1.5">{t.label}<Badge tone="brand">変更あり</Badge></span> : t.label };
              })}
            />
          </div>
          <div className="p-5">{current && drafts[current.key] ? <TemplateEditor key={current.key} template={current} draft={drafts[current.key]} onChange={(d) => setDrafts({ ...drafts, [current.key]: d })} /> : null}</div>
        </Card>
      </div>
    </div>
  );
}
