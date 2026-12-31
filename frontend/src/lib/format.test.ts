import { expect, test } from "vitest";
import { accountNames, ago, duration, outcome, person, repeats, title } from "./format";
import type { ToolCall } from "./types";

const call = (values: Partial<ToolCall>): ToolCall => ({
  id: "1",
  position: 1,
  tool: "send_email",
  system: "mail",
  writes: true,
  arguments: { to: "priya.nair@northline.example" },
  status: "proposed",
  result: null,
  error: null,
  note: "",
  edited: false,
  decided_by: null,
  decided_at: null,
  created_at: "2026-08-10T10:00:00Z",
  finished_at: null,
  requests: [],
  ...values,
});

test("addresses read as names", () => {
  expect(person("priya.nair@northline.example")).toBe("Priya Nair");
  expect(person("ERP event")).toBe("ERP event");
  expect(title(call({}))).toBe("Email Priya Nair");
});

test("a cancelled action does not claim that a person declined it", () => {
  expect(outcome(call({ status: "rejected", note: "The run was cancelled" }))).toBe(
    "The run was cancelled",
  );
  expect(
    outcome(call({ status: "rejected", decided_by: "marcus@x.example", note: "Not now" })),
  ).toBe("Declined by Marcus: Not now");
});

test("a note names the account, not its ID", () => {
  const result = { matched: [{ account: { id: "acc_1", name: "Tidewater Hotels" } }] };
  const names = accountNames([call({ tool: "match_customers", result })]);
  const note = call({ tool: "add_account_note", arguments: { account_id: "acc_1", text: "Hi" } });
  expect(title(note, names)).toBe("Add a note to Tidewater Hotels");
});

test("uncertain matches are always mentioned", () => {
  const result = { matched: [{}, {}], needs_confirmation: [{}] };
  expect(outcome(call({ tool: "match_customers", writes: false, status: "done", result }))).toBe(
    "2 customers matched, 1 not certain",
  );
});

test("only later attempts count as repeats", () => {
  const request = {
    system: "erp",
    method: "GET",
    path: "/",
    error: null,
    duration_ms: 1,
    at: "",
  } as const;
  const requests = [1, 2, 3, 1].map((attempt) => ({ ...request, attempt, status_code: 200 }));
  expect(repeats(call({ requests }))).toBe(2);
});

test("times", () => {
  const now = Date.parse("2026-08-10T12:00:00Z");
  expect(ago("2026-08-10T11:59:50Z", now)).toBe("just now");
  expect(ago("2026-08-09T11:00:00Z", now)).toBe("yesterday");
  expect(duration(340)).toBe("340 ms");
  expect(duration(4200)).toBe("4.2 s");
});
