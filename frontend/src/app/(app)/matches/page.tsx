"use client";

import { useState } from "react";
import { useCan } from "@/components/shell";
import { Button, LineSign, Loading, PageTitle, Problem } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { person } from "@/lib/format";
import type { Match } from "@/lib/types";

const NONE = "none";

function Unsure({ match, onDone }: { match: Match; onDone: () => Promise<unknown> }) {
  const canApprove = useCan("approve");
  const { data: accounts } = useApi<{ id: string; name: string }[]>(
    canApprove ? "/matches/accounts" : null,
  );
  const [choice, setChoice] = useState(match.account_id ?? NONE);
  const [problem, setProblem] = useState("");

  async function save() {
    try {
      const account_id = choice === NONE ? null : choice;
      await api(`/matches/${match.customer_no}`, "PUT", { account_id });
      await onDone();
    } catch (failure) {
      setProblem((failure as ApiError).message);
    }
  }

  return (
    <li className="grid gap-x-8 gap-y-3 py-5 md:grid-cols-[1fr_1.5fr] md:items-center">
      <div>
        <p className="text-lg font-extrabold">{match.customer_name}</p>
        <p className="text-soft">
          {match.customer_no}.{" "}
          {match.account_name
            ? `Looks ${Math.round(match.confidence * 100)}% like ${match.account_name}`
            : "No similar account found"}
        </p>
      </div>
      {canApprove && (
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label={`CRM account of ${match.customer_name}`}
            value={choice}
            onChange={(event) => setChoice(event.target.value)}
            className="min-h-11 min-w-0 flex-1 rounded-[4px] border-2 border-rule bg-paper px-2 pt-0.5"
          >
            <option value={NONE}>Not in the CRM</option>
            {accounts?.map((account) => (
              <option key={account.id} value={account.id}>
                {account.name}
              </option>
            ))}
          </select>
          <Button tone="primary" onClick={save}>
            Confirm
          </Button>
        </div>
      )}
      <Problem>{problem}</Problem>
    </li>
  );
}

export default function Matches() {
  const { data: rows, error, mutate } = useApi<Match[]>("/matches");
  const unsure = rows?.filter(
    (row) => row.status === "suggested" || (row.status === "unmatched" && !row.decided_by),
  );
  const settled = rows?.filter((row) => !unsure?.includes(row));
  return (
    <>
      <PageTitle title="Matches">
        The ERP and the CRM have no ID in common, so customers are matched by reference, tax number
        and name. The agent contacts nobody about a customer that is only a guess.
      </PageTitle>
      <Problem>{error?.message}</Problem>
      {!rows && !error && <Loading />}
      {!!unsure?.length && (
        <section className="mb-12 border-t-[3px] border-wait bg-wait-wash/50 px-4 pt-4 sm:px-6">
          <h2 className="text-2xl">Is this the same company?</h2>
          <ul className="divide-y divide-rule">
            {unsure.map((row) => (
              <Unsure key={row.customer_no} match={row} onDone={() => mutate()} />
            ))}
          </ul>
        </section>
      )}
      {!!settled?.length && (
        <section>
          <h2 className="text-2xl">Settled</h2>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-xl text-left">
              <thead className="border-y-2 border-ink">
                <tr>
                  <th className="py-2 pr-6">
                    <LineSign system="erp" /> customer
                  </th>
                  <th className="py-2 pr-6">
                    <LineSign system="crm" /> account
                  </th>
                  <th className="py-2">How we know</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule">
                {settled.map((row) => (
                  <tr key={row.customer_no}>
                    <td className="py-2.5 pr-6">
                      <span className="font-bold">{row.customer_name}</span>
                      <span className="block text-sm text-soft">{row.customer_no}</span>
                    </td>
                    <td className="py-2.5 pr-6 font-bold">
                      {row.account_name ?? "Not in the CRM"}
                    </td>
                    <td className="py-2.5 text-soft">
                      {row.decided_by ? `${person(row.decided_by)} confirmed it` : row.method}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
