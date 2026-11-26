import type { FollowReason } from "@/lib/types";

export const FOLLOW_TONE: Record<FollowReason, "warn" | "ai" | "web" | "brand"> = {
  ticket_expiring: "warn",
  interval_overdue: "ai",
  new_no_return: "web",
  ticket_finished: "brand",
};
