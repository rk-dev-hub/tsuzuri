import { useQuery } from "@tanstack/react-query";
import { api, qs } from "./api";
import type { CustomerTicket, Plan, StaffUser } from "./types";

export function useStaffList(storeId: string | null, includeInactive = false) {
  return useQuery({
    queryKey: ["users", storeId, includeInactive],
    queryFn: () => api<StaffUser[]>(`/users${qs({ store_id: storeId, include_inactive: includeInactive })}`),
    enabled: !!storeId,
    staleTime: 60_000,
    select: (users) => users.filter((u) => u.role === "staff" && (includeInactive || u.store_id === storeId)),
  });
}

export function usePlans(storeId: string | null, includeInactive = false) {
  return useQuery({
    queryKey: ["ticket-plans", storeId, includeInactive],
    queryFn: () => api<Plan[]>(`/ticket-plans${qs({ store_id: storeId, include_inactive: includeInactive })}`),
    enabled: !!storeId,
    staleTime: 60_000,
  });
}

export function useCustomerTickets(customerId: string | null | undefined) {
  return useQuery({
    queryKey: ["customer-tickets", customerId],
    queryFn: () => api<CustomerTicket[]>(`/customers/${customerId}/tickets`),
    enabled: !!customerId,
  });
}

export const STATUS_LABEL = {
  confirmed: "予約",
  completed: "完了",
  cancelled: "キャンセル",
  no_show: "無断キャンセル",
} as const;

export const NOTE_KIND = {
  counseling: "カウンセリング",
  session: "セッション記録",
  condition: "体調・注意",
  goal: "目標",
} as const;

export const SOURCE_LABEL = { web: "Web", manual: "店頭", phone: "電話" } as const;
