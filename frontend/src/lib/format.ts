import type { ToolCall } from "./types";

export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

export function duration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.round(ms / 60_000)} min`;
}

export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "marcus.webb@northline.example" becomes "Marcus Webb". Other text stays as it is. */
export function person(address: string | null): string {
  if (!address) return "Someone";
  if (!address.includes("@")) return address;
  const words = address.split("@")[0]!.split(/[._]/);
  return words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

const list = (call: ToolCall, key: string) => (call.result?.[key] as unknown[] | undefined) ?? [];

interface Named {
  id: string;
  name: string;
}

/** Names of the CRM accounts this run has looked up, by ID. An ID alone tells an approver nothing. */
export function accountNames(calls: ToolCall[]): Record<string, string> {
  const found = calls.flatMap((call) => [
    ...(list(call, "accounts") as Named[]),
    ...(list(call, "matched") as { account: Named }[]).map((item) => item.account),
  ]);
  return Object.fromEntries(found.map((account) => [account.id, account.name]));
}

/** What a stop on the map is called. */
export function title(call: ToolCall, accounts: Record<string, string> = {}): string {
  const given = call.arguments;
  switch (call.tool) {
    case "list_delayed_orders":
      return "Look up delayed orders";
    case "list_orders":
      return "Look up orders";
    case "match_customers":
      return "Find the accounts and their managers";
    case "find_accounts":
      return given.query ? `Find the account ${given.query}` : "List the accounts";
    case "check_stock":
      return `Check the stock of ${given.sku}`;
    case "send_email":
      return `Email ${person(String(given.to))}`;
    case "post_message":
      return `Post in ${given.channel}`;
    case "add_account_note":
      return `Add a note to ${accounts[String(given.account_id)] ?? given.account_id}`;
    default:
      return call.tool.replaceAll("_", " ");
  }
}

/** One line about how the stop went. */
export function outcome(call: ToolCall): string {
  switch (call.status) {
    case "running":
      return "Working on it";
    case "proposed":
      return "Needs a decision";
    case "approved":
      return `Approved by ${person(call.decided_by)}, on its way`;
    case "rejected":
      return call.decided_by
        ? `Declined by ${person(call.decided_by)}${call.note ? `: ${call.note}` : ""}`
        : call.note || "Declined";
    case "failed":
      return call.error ?? "Did not work";
  }
  if (call.writes) {
    const what = call.tool === "add_account_note" ? "Added" : "Sent";
    return `${what}. ${call.edited ? "Changed and approved" : "Approved"} by ${person(call.decided_by)}`;
  }
  if (call.tool === "match_customers") {
    const unsure = list(call, "needs_confirmation").length;
    const sure = `${count(list(call, "matched").length, "customer")} matched`;
    return unsure ? `${sure}, ${unsure} not certain` : sure;
  }
  if (call.tool === "find_accounts") return count(list(call, "accounts").length, "account");
  if (call.tool === "check_stock") return `${call.result?.on_hand} on hand`;
  return count(list(call, "orders").length, "order");
}

/** Requests that had to be repeated, which is worth showing without opening the details. */
export function repeats(call: ToolCall): number {
  return call.requests.filter((request) => request.attempt > 1).length;
}
