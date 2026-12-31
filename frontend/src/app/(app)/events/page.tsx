"use client";

import Link from "next/link";
import { LineSign, Loading, PageTitle, Problem } from "@/components/ui";
import { useApi } from "@/lib/api";
import { ago } from "@/lib/format";
import type { ErpEvent } from "@/lib/types";

const describe = (event: ErpEvent) =>
  event.type === "SalesOrder.Delayed" ? `Order ${event.payload.OrderNo} is delayed` : event.type;

export default function Events() {
  const { data: events, error } = useApi<ErpEvent[]>("/events", { refreshInterval: 4000 });
  return (
    <>
      <PageTitle title="Events">
        What the ERP reported on its own. Each event is checked for its signature and handled once,
        even when it is delivered twice.
      </PageTitle>
      <Problem>{error?.message}</Problem>
      {!events && !error && <Loading />}
      {events?.length === 0 && (
        <p className="max-w-xl border-t-2 border-ink pt-4">
          No events yet. An admin can delay an order on the{" "}
          <Link href="/connections" className="font-bold underline underline-offset-4">
            Connections page
          </Link>{" "}
          to see one arrive.
        </p>
      )}
      {!!events?.length && (
        <ul className="divide-y divide-rule border-t-2 border-ink">
          {events.map((event) => (
            <li key={event.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-4">
              <LineSign system="erp" />
              <span className="text-lg font-bold">{describe(event)}</span>
              <span className="text-soft">{ago(event.received_at)}</span>
              {event.run_id && (
                <Link
                  href={`/runs/${event.run_id}`}
                  className="ml-auto font-bold underline underline-offset-4"
                >
                  See what the agent prepared
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
