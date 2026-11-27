import { useInfiniteQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Empty, PageHeader, Select, Skeleton } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useStore } from "@/lib/store";
import type { AuditEntry } from "@/lib/types";

const ACTIONS: Record<string, string> = {
  "auth.": "ログイン・認証",
  "reservation.": "予約",
  "visit.": "来店",
  "ticket.": "チケット",
  "closing.": "営業終了",
  "user.": "スタッフ",
  "store.": "店舗",
  "ticket_plan.": "チケットプラン",
  "business_settings.": "事業者設定",
};

const LABEL: Record<string, string> = {
  "auth.login": "ログイン",
  "auth.login_failed": "ログイン失敗",
  "auth.password_changed": "パスワード変更",
  "auth.totp_enabled": "2段階認証を有効化",
  "auth.totp_disabled": "2段階認証を無効化",
  "reservation.completed": "来店済みにした",
  "reservation.cancelled": "予約をキャンセル",
  "reservation.no_show": "無断キャンセルにした",
  "reservation.restore": "予約に戻した",
  "visit.walk_in": "予約なしの来店を記録",
  "ticket.grant": "チケットを付与",
  "closing.close": "営業を終了",
  "user.created": "スタッフを追加",
  "user.updated": "スタッフ情報を変更",
  "user.password_reset": "パスワードを再設定",
  "store.created": "店舗を追加",
  "store.updated": "店舗を変更",
  "ticket_plan.created": "プランを追加",
  "ticket_plan.updated": "プランを変更",
  "business_settings.updated": "事業者設定を変更",
  "business_settings.icon_updated": "アイコンを変更",
  "business_settings.icon_deleted": "アイコンを削除",
};

const PAGE = 50;

export default function AuditPage() {
  const { stores } = useStore();
  const [action, setAction] = useState("");
  const [storeFilter, setStoreFilter] = useState("");
  const query = useInfiniteQuery({
    queryKey: ["audit", action, storeFilter],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => api<AuditEntry[]>(`/audit-logs${qs({ action, store_id: storeFilter, before: pageParam, limit: PAGE })}`),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].created_at : null),
  });
  const rows = query.data?.pages.flat() ?? [];
  const storeName = (id: string | null) => stores.find((s) => s.id === id)?.name;
  return (
    <div className="animate-in">
      <PageHeader title="操作ログ" description="誰が・いつ・何をしたかの記録です。変更・削除はできません。" />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select value={action} onChange={(e) => setAction(e.target.value)} className="h-9 w-48" aria-label="操作の種類">
          <option value="">すべての操作</option>
          {Object.entries(ACTIONS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        <Select value={storeFilter} onChange={(e) => setStoreFilter(e.target.value)} className="h-9 w-48" aria-label="店舗">
          <option value="">すべての店舗</option>
          {stores.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
      </div>
      {query.isPending ? (
        <Skeleton className="h-96" />
      ) : rows.length === 0 ? (
        <Empty icon={<ScrollText className="size-5" />} title="記録がありません" />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="text-muted border-line border-b text-left text-xs">
                <th className="px-5 py-3 font-medium">日時</th>
                <th className="px-3 py-3 font-medium">操作した人</th>
                <th className="px-3 py-3 font-medium">操作</th>
                <th className="px-5 py-3 font-medium">店舗</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-line border-b last:border-0">
                  <td className="text-muted tabular px-5 py-2.5 text-xs whitespace-nowrap">{dateTime(r.created_at)}</td>
                  <td className="px-3 py-2.5">{r.actor_label}</td>
                  <td className="px-3 py-2.5">
                    <span className={r.action.endsWith("failed") ? "text-danger" : ""}>{LABEL[r.action] ?? r.action}</span>
                    {r.detail && "by" in r.detail && r.detail.by === "closing" ? <Badge tone="muted" className="ml-1.5">営業終了時</Badge> : null}
                  </td>
                  <td className="text-muted px-5 py-2.5 text-xs">{storeName(r.store_id) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      {query.hasNextPage ? (
        <div className="mt-4 flex justify-center">
          <Button onClick={() => void query.fetchNextPage()} loading={query.isFetchingNextPage}>
            さらに読み込む
          </Button>
        </div>
      ) : null}
    </div>
  );
}
