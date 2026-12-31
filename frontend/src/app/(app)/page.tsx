"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button, Loading, Problem, Status } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { ago, person } from "@/lib/format";
import type { Run } from "@/lib/types";

const EXAMPLES = [
  "Find customers whose orders are delayed and notify the account manager",
  "Post the delayed orders to #sales",
  "How much stock do we have of TWL-HOT?",
  "Give me an overview of Tidewater Hotels",
];

export default function Ask() {
  const router = useRouter();
  const { data: runs, error } = useApi<Run[]>("/runs", { refreshInterval: 4000 });
  const [question, setQuestion] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function ask(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const run = await api<Run>("/runs", "POST", { question });
      router.push(`/runs/${run.id}`);
    } catch (failure) {
      setProblem((failure as ApiError).message);
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-x-14 gap-y-12 lg:grid-cols-[1.25fr_1fr]">
      <section>
        <h1 className="text-4xl sm:text-5xl">
          <label htmlFor="question">What needs doing?</label>
        </h1>
        <form onSubmit={ask} className="mt-6">
          <textarea
            id="question"
            required
            minLength={3}
            maxLength={2000}
            rows={4}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Ask about customers, orders or stock, or say who should hear about them"
            className="block w-full resize-y rounded-[4px] border-[3px] border-ink p-4 text-xl leading-snug placeholder:text-soft"
          />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-soft">You see every message before it is sent.</p>
            <Button tone="primary" type="submit" disabled={busy || question.trim().length < 3}>
              Ask
            </Button>
          </div>
          <div className="mt-3">
            <Problem>{problem}</Problem>
          </div>
        </form>
        <h2 className="mt-8 text-lg">Requests to start from</h2>
        <ul className="mt-2 divide-y divide-rule border-y border-rule">
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button
                type="button"
                onClick={() => {
                  setQuestion(example);
                  document.getElementById("question")?.focus();
                }}
                className="min-h-11 w-full pt-2.5 pb-2 text-left hover:bg-ground"
              >
                {example}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2 className="text-2xl">Recent runs</h2>
        <Problem>{error?.message}</Problem>
        {!runs && !error && <Loading />}
        {runs?.length === 0 && (
          <p className="mt-3 text-soft">Your first question will show up here.</p>
        )}
        <ul className="mt-3 divide-y divide-rule border-t-2 border-ink empty:hidden">
          {runs?.map((run) => (
            <li key={run.id}>
              <Link href={`/runs/${run.id}`} className="block py-3 hover:bg-ground">
                <span className="line-clamp-2 leading-snug font-bold">{run.question}</span>
                <span className="mt-1 flex flex-wrap items-center justify-between gap-x-4 text-[0.95rem]">
                  <Status value={run.status} />
                  <span className="text-soft">
                    {person(run.started_by)}, {ago(run.created_at)}
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
