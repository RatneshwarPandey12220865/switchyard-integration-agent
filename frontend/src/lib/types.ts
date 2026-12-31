export type SystemId = "crm" | "erp" | "mail" | "chat";
export type RunStatus = "queued" | "running" | "waiting" | "succeeded" | "failed" | "cancelled";
export type CallStatus = "running" | "proposed" | "approved" | "rejected" | "done" | "failed";

export interface Me {
  name: string;
  email: string;
  role: string;
  permissions: string[];
}

export interface Run {
  id: string;
  question: string;
  status: RunStatus;
  answer: string | null;
  error: string | null;
  source: "person" | "event";
  started_by: string;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  created_at: string;
  finished_at: string | null;
}

export interface HttpCall {
  system: SystemId;
  method: string;
  path: string;
  attempt: number;
  status_code: number | null;
  error: string | null;
  duration_ms: number;
  at: string;
}

export interface ToolCall {
  id: string;
  position: number;
  tool: string;
  system: SystemId;
  writes: boolean;
  arguments: Record<string, unknown>;
  status: CallStatus;
  result: Record<string, unknown> | null;
  error: string | null;
  note: string;
  edited: boolean;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
  finished_at: string | null;
  requests: HttpCall[];
}

export interface RunDetail extends Run {
  tool_calls: ToolCall[];
}

export interface Connection {
  system: SystemId;
  name: string;
  sign_in: "person" | "application";
  state: "ready" | "failing" | "paused" | "disconnected";
  connected_by: string | null;
  last_success_at: string | null;
  last_error: string | null;
  sandbox_mode?: "ok" | "down" | "slow" | "throttled" | null;
}

export interface Match {
  customer_no: string;
  customer_name: string;
  account_id: string | null;
  account_name: string | null;
  method: string;
  confidence: number;
  status: "certain" | "suggested" | "confirmed" | "unmatched";
  decided_by: string | null;
}

export interface ErpEvent {
  id: string;
  system: string;
  type: string;
  payload: Record<string, unknown>;
  run_id: string | null;
  received_at: string;
}

export interface Order {
  number: string;
  customer_name: string;
  promised: string;
  expected: string;
  days_late: number;
  value: number;
  currency: string;
  status: string;
}

export interface Account {
  id: string;
  name: string;
  tier: string;
  manager_name: string;
  manager_email: string;
}
