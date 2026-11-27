import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircle, RefreshCw, ShieldAlert, Sparkles, Undo2 } from "lucide-react";
import type { ReactNode } from "react";
import { AiLabel } from "@/components/brand";
import { Button, Skeleton } from "@/components/ui";
import { api, qs } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Briefing } from "@/lib/types";

function Row({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3">
      <span className="text-ai mt-0.5 [&_svg]:size-4">{icon}</span>
      <div className="min-w-0">
        <p className="text-muted text-[11.5px] font-semibold">{label}</p>
        <p className="mt-0.5 text-[13.5px] leading-relaxed">{children}</p>
      </div>
    </div>
  );
}

export function BriefingPanel({ reservationId, compact }: { reservationId: string; compact?: boolean }) {
  const client = useQueryClient();
  const key = ["briefing", reservationId];
  const query = useQuery({ queryKey: key, queryFn: () => api<Briefing>(`/ai/briefings/${reservationId}`), staleTime: 5 * 60_000 });
  const refresh = async () => {
    const data = await api<Briefing>(`/ai/briefings/${reservationId}${qs({ refresh: true })}`);
    client.setQueryData(key, data);
  };
  const b = query.data;
  return (
    <section className="border-ai-line bg-ai-soft rounded-[14px] border p-4" aria-label="Tsuzuri のブリーフィング">
      <div className="mb-3 flex items-center justify-between gap-2">
        <AiLabel source={b?.source} />
        <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={query.isFetching} icon={<RefreshCw className="size-3.5" />}>
          作り直す
        </Button>
      </div>
      {query.isPending ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
        </div>
      ) : query.isError ? (
        <p className="text-danger text-sm">{(query.error as Error).message}</p>
      ) : b ? (
        <div className="flex flex-col gap-3.5">
          <Row icon={<Undo2 />} label="前回までの様子">{b.recap}</Row>
          <Row icon={<ShieldAlert />} label="今日気をつけること">{b.cautions}</Row>
          <Row icon={<Sparkles />} label="今日の提案">{b.suggestion}</Row>
          {!compact ? <Row icon={<MessageCircle />} label="話題のきっかけ">{b.conversation_starter}</Row> : null}
          <p className="text-faint text-[11px]">
            {dateTime(b.generated_at)} に作成{b.rate_limited ? "・利用回数の上限に達したためテンプレートで表示" : ""}。内容は記録から作った下書きです。
          </p>
        </div>
      ) : null}
    </section>
  );
}
