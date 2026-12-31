"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { LineNames, Stop, Terminus } from "@/components/map";
import { firstChoice, Preview, Proposal, type Choice } from "@/components/proposal";
import { Details } from "@/components/result";
import { useCan } from "@/components/shell";
import { Button, LineSign, Loading, Problem, Status } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { accountNames, ago, count, duration, outcome, person, repeats, title } from "@/lib/format";
import type { RunDetail } from "@/lib/types";

const MOVING = ["queued", "running"];

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const canApprove = useCan("approve");
  const {
    data: run,
    error,
    mutate,
  } = useApi<RunDetail>(`/runs/${id}`, {
    refreshInterval: (latest) => (!latest || MOVING.includes(latest.status) ? 700 : 5000),
  });
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  if (!run) return error ? <Problem>{error.message}</Problem> : <Loading />;
  const proposed = run.tool_calls.filter((call) => call.status === "proposed");
  const deciding = canApprove && run.status === "waiting" && proposed.length > 0;
  const choiceFor = (call: (typeof proposed)[number]) => choices[call.id] ?? firstChoice(call);
  const accounts = accountNames(run.tool_calls);
  const approved = proposed.filter((call) => choiceFor(call).approve).length;
  const declined = proposed.length - approved;

  async function send(path: string, body?: unknown) {
    setBusy(true);
    setProblem("");
    try {
      await mutate(await api<RunDetail>(`/runs/${id}/${path}`, "POST", body), {
        revalidate: false,
      });
    } catch (failure) {
      setProblem((failure as ApiError).message);
    }
    setBusy(false);
  }

  const decide = () =>
    send("decisions", {
      decisions: proposed.map((call) => {
        const choice = choiceFor(call);
        return {
          tool_call_id: call.id,
          approve: choice.approve,
          arguments: choice.approve ? choice.arguments : null,
          note: choice.approve ? "" : choice.note,
        };
      }),
    });

  const finished = run.finished_at
    ? new Date(run.finished_at).getTime() - new Date(run.created_at).getTime()
    : null;
  const label = [
    approved && `Approve ${proposed.length === 1 ? "" : approved}`.trim(),
    declined &&
      `${approved ? "decline" : "Decline"} ${proposed.length === 1 ? "" : declined}`.trim(),
  ]
    .filter(Boolean)
    .join(" and ");

  return (
    <>
      <header className="flex flex-wrap items-start justify-between gap-x-10 gap-y-4">
        <div className="max-w-3xl">
          <h1 className="text-3xl sm:text-4xl">{run.question}</h1>
          <p className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1">
            <Status value={run.status} />
            <span className="text-soft">
              {run.source === "event"
                ? "Started by an ERP event"
                : `Asked by ${person(run.started_by)}`}
              , {ago(run.created_at)}
            </span>
          </p>
        </div>
        {!run.finished_at && (
          <Button disabled={busy} onClick={() => send("cancel")}>
            Cancel run
          </Button>
        )}
      </header>

      <div className="mt-5 max-w-3xl space-y-4 text-lg leading-relaxed">
        {run.finished_at && run.answer && <p className="whitespace-pre-line">{run.answer}</p>}
        {run.status === "waiting" && (
          <p>
            Nothing has been sent yet. {count(proposed.length, "action needs", "actions need")} a
            decision{canApprove ? " below." : ", and an approver can make it."}
          </p>
        )}
        <Problem>{run.error}</Problem>
      </div>

      <section className="mt-10" aria-labelledby="route">
        <h2 id="route" className="sr-only">
          What the agent did
        </h2>
        <LineNames />
        <ol>
          <Terminus>
            <p className="font-bold">Question received</p>
          </Terminus>
          {run.tool_calls.map((call) => {
            const again = repeats(call);
            const open = deciding && call.status === "proposed";
            return (
              <Stop key={call.id} system={call.system} status={call.status}>
                <h3 className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-lg">
                  <LineSign system={call.system} />
                  <span className="pt-0.5">{title(call, accounts)}</span>
                </h3>
                <p className={call.status === "failed" ? "text-bad" : "text-soft"}>
                  {outcome(call)}
                  {again > 0 && `. ${count(again, "request")} had to be repeated`}
                </p>
                {open ? (
                  <Proposal
                    call={call}
                    choice={choiceFor(call)}
                    onChange={(choice) => setChoices({ ...choices, [call.id]: choice })}
                  />
                ) : (
                  call.writes && <Preview values={call.arguments} />
                )}
                <Details call={call} />
              </Stop>
            );
          })}
          <Terminus end>
            <p className="font-bold">
              {finished !== null
                ? `Finished after ${duration(finished)}`
                : run.status === "waiting"
                  ? "Waiting for a decision"
                  : "Thinking about the next step"}
            </p>
            {run.model && (
              <p className="text-soft">
                Planned by {run.model === "offline-planner" ? "the offline planner" : run.model}
                {run.input_tokens > 0 &&
                  `, ${(run.input_tokens + run.output_tokens).toLocaleString("en-GB")} tokens, $${run.cost_usd.toFixed(3)}`}
              </p>
            )}
          </Terminus>
        </ol>
      </section>

      <Problem>{problem}</Problem>
      {deciding && (
        <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center justify-between gap-3 border-t-[3px] border-ink bg-paper px-4 py-4 sm:mx-0 sm:px-0">
          <p>
            Approved actions run straight away, in this order.
            {declined > 0 && " Declined ones are never sent."}
          </p>
          <Button tone="primary" disabled={busy} onClick={decide}>
            {label}
          </Button>
        </div>
      )}
    </>
  );
}
