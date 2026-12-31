"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useCan } from "@/components/shell";
import { Button, LineSign, Loading, PageTitle, Problem } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import { ago, person } from "@/lib/format";
import type { Connection } from "@/lib/types";

const STATE: Record<Connection["state"], [string, string]> = {
  ready: ["In service", "bg-mail"],
  failing: ["Having trouble", "bg-erp"],
  paused: ["Paused after repeated failures", "bg-bad"],
  disconnected: ["Not connected", "bg-soft"],
};
const MODES = [
  ["ok", "Normal"],
  ["slow", "Slow"],
  ["throttled", "Rate limited"],
  ["down", "Down"],
] as const;

function Board() {
  const canManage = useCan("manage");
  const query = useSearchParams();
  const { data, error, mutate } = useApi<{ items: Connection[]; sandbox: boolean }>(
    "/connections",
    {
      refreshInterval: 4000,
    },
  );
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  if (!data) return error ? <Problem>{error.message}</Problem> : <Loading />;

  async function run(action: () => Promise<unknown>, done = "") {
    setProblem("");
    setNotice("");
    try {
      await action();
      setNotice(done);
      await mutate();
    } catch (failure) {
      setProblem((failure as ApiError).message);
    }
  }

  const failed = query.get("problem");
  return (
    <>
      <div className="mb-6 space-y-3 empty:hidden">
        {failed && (
          <Problem>The sign-in to {failed} did not complete. Start it again from here.</Problem>
        )}
        <Problem>{problem}</Problem>
        {notice && (
          <p role="status" className="rounded-[4px] bg-ground px-3 py-2.5">
            {notice}
          </p>
        )}
      </div>
      <ul className="border-t-[3px] border-ink">
        {data.items.map((item) => {
          const [state, dot] = STATE[item.state];
          return (
            <li
              key={item.system}
              className="grid gap-x-8 gap-y-4 border-b border-rule py-6 md:grid-cols-[6rem_1fr_auto] md:items-center"
            >
              <LineSign system={item.system} large />
              <div>
                <p className="flex items-center gap-2 text-xl font-extrabold">
                  <span aria-hidden className={`size-3 rounded-full ${dot}`} />
                  {state}
                </p>
                <p className="text-soft">
                  {item.sign_in === "application"
                    ? "Signs in by itself with its own credentials"
                    : item.connected_by
                      ? `Acts for ${person(item.connected_by)}`
                      : "Needs an admin to sign in once"}
                  {item.last_success_at && `. Last answer ${ago(item.last_success_at)}`}
                </p>
                {item.last_error && item.state !== "ready" && (
                  <p className="text-bad">{item.last_error}</p>
                )}
              </div>
              {canManage && (
                <div className="flex flex-wrap items-center gap-4 md:justify-end">
                  {data.sandbox && item.sandbox_mode && (
                    <label className="flex items-center gap-2">
                      <span className="text-soft">Simulate</span>
                      <select
                        value={item.sandbox_mode}
                        onChange={(event) => {
                          const mode = event.target.value;
                          void run(() =>
                            api(`/connections/${item.system}/sandbox?mode=${mode}`, "PUT"),
                          );
                        }}
                        className="min-h-11 rounded-[4px] border-2 border-rule bg-paper px-2 pt-0.5"
                      >
                        {MODES.map(([mode, name]) => (
                          <option key={mode} value={mode}>
                            {name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {item.sign_in === "person" &&
                    (item.state === "disconnected" ? (
                      // A real navigation: the browser leaves for the other system's consent page.
                      <a
                        href={`/api/connections/${item.system}/start`}
                        className="inline-flex min-h-11 items-center rounded-[4px] bg-ink px-5 pt-0.5 font-bold text-white hover:bg-[#2b3466]"
                      >
                        Connect
                      </a>
                    ) : (
                      <Button
                        onClick={() =>
                          run(() => api(`/connections/${item.system}/disconnect`, "POST"))
                        }
                      >
                        Disconnect
                      </Button>
                    ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {canManage && data.sandbox && (
        <section className="mt-10 flex flex-wrap items-center justify-between gap-6 bg-ground p-6">
          <div className="max-w-xl">
            <h2 className="text-xl">Let something happen in the ERP</h2>
            <p className="mt-1 text-soft">
              Pushes back the delivery of order SO-88063. The ERP reports that with a signed event,
              and the agent prepares an email to the account manager.
            </p>
          </div>
          <Button
            onClick={() =>
              run(
                () => api("/connections/erp/sandbox/delay", "POST"),
                "Order SO-88063 is delayed. The event and its run are on the Events page.",
              )
            }
          >
            Delay order SO-88063
          </Button>
        </section>
      )}
    </>
  );
}

export default function Connections() {
  return (
    <>
      <PageTitle title="Connections">
        The systems the agent can reach. A system that keeps failing is left alone for 30 seconds,
        so the agent can say so instead of waiting for it.
      </PageTitle>
      <Suspense fallback={<Loading />}>
        <Board />
      </Suspense>
    </>
  );
}
