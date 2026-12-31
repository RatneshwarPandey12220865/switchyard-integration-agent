"use client";

import { field, Field } from "./ui";
import type { ToolCall } from "@/lib/types";

export interface Choice {
  approve: boolean;
  arguments: Record<string, string>;
  note: string;
}

const LABELS: Record<string, string> = {
  to: "To",
  subject: "Subject",
  body: "Message",
  text: "Text",
  channel: "Channel",
};

export const firstChoice = (call: ToolCall): Choice => ({
  approve: true,
  arguments: Object.fromEntries(
    Object.entries(call.arguments).map(([key, value]) => [key, String(value)]),
  ),
  note: "",
});

export function Preview({ values }: { values: Record<string, unknown> }) {
  return (
    <dl className="mt-3 max-w-2xl space-y-1 border-l-4 border-rule pl-4">
      {Object.entries(values)
        .filter(([key]) => key !== "account_id")
        .map(([key, value]) => (
          <div key={key}>
            <dt className="inline text-soft">{LABELS[key] ?? key}: </dt>
            <dd
              className={key === "body" || key === "text" ? "mt-1 whitespace-pre-line" : "inline"}
            >
              {String(value)}
            </dd>
          </div>
        ))}
    </dl>
  );
}

/** An action the agent wants to take, with everything that would go out open for changes. */
export function Proposal({
  call,
  choice,
  onChange,
}: {
  call: ToolCall;
  choice: Choice;
  onChange: (choice: Choice) => void;
}) {
  const options = [
    [true, "Approve"],
    [false, "Decline"],
  ] as const;
  return (
    <div className="mt-3 max-w-2xl rounded-[4px] bg-ground p-4 sm:p-5">
      {choice.approve ? (
        <div className="space-y-3">
          {Object.entries(choice.arguments).map(([key, value]) => {
            const set = (next: string) =>
              onChange({ ...choice, arguments: { ...choice.arguments, [key]: next } });
            const long = key === "body" || key === "text";
            if (key === "account_id") return null; // the heading names the account
            return (
              <Field key={key} name={LABELS[key] ?? key}>
                {long ? (
                  <textarea
                    className={`${field} field-sizing-content min-h-16`}
                    value={value}
                    onChange={(event) => set(event.target.value)}
                  />
                ) : (
                  <input
                    className={field}
                    value={value}
                    onChange={(event) => set(event.target.value)}
                  />
                )}
              </Field>
            );
          })}
        </div>
      ) : (
        <Field name="Why not? The agent takes this into account.">
          <input
            className={field}
            value={choice.note}
            onChange={(event) => onChange({ ...choice, note: event.target.value })}
          />
        </Field>
      )}
      <fieldset className="mt-4 flex gap-6">
        <legend className="sr-only">Decision</legend>
        {options.map(([approve, name]) => (
          <label key={name} className="flex min-h-8 cursor-pointer items-center gap-2 font-bold">
            <input
              type="radio"
              name={call.id}
              checked={choice.approve === approve}
              onChange={() => onChange({ ...choice, approve })}
              className="size-5 accent-ink"
            />
            <span className="pt-0.5">{name}</span>
          </label>
        ))}
      </fieldset>
    </div>
  );
}
