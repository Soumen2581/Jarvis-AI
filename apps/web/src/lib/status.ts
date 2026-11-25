type BadgeVariant = "default" | "success" | "warning" | "danger" | "info" | "muted";

export function taskStatusVariant(status: string): BadgeVariant {
  switch (status) {
    case "completed":
      return "success";
    case "failed":
      return "danger";
    case "running":
    case "queued":
      return "info";
    case "blocked":
      return "warning";
    case "cancelled":
      return "muted";
    default:
      return "default";
  }
}

export function formatDate(value: string | null | undefined) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}
