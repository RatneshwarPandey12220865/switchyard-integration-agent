import { count, day, duration } from "@/lib/format";
import type { Account, HttpCall, Order, ToolCall } from "@/lib/types";

function Orders({ orders }: { orders: Order[] }) {
  if (!orders.length) return <p>No orders.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-lg text-left">
        <thead className="border-b-2 border-ink">
          <tr>
            <th className="py-1.5 pr-4">Order</th>
            <th className="py-1.5 pr-4">Customer in the ERP</th>
            <th className="py-1.5 pr-4">Promised</th>
            <th className="py-1.5 pr-4">Expected</th>
            <th className="py-1.5 pr-4 text-right">Days late</th>
            <th className="py-1.5 text-right">Value</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-rule tabular-nums">
          {orders.map((order) => (
            <tr key={order.number}>
              <td className="py-1.5 pr-4 font-bold whitespace-nowrap">{order.number}</td>
              <td className="py-1.5 pr-4">{order.customer_name}</td>
              <td className="py-1.5 pr-4 whitespace-nowrap">{day(order.promised)}</td>
              <td className="py-1.5 pr-4 whitespace-nowrap">{day(order.expected)}</td>
              <td className="py-1.5 pr-4 text-right">{order.days_late}</td>
              <td className="py-1.5 text-right whitespace-nowrap">
                {order.currency} {order.value.toLocaleString("en-GB")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Accounts({ accounts }: { accounts: Account[] }) {
  return (
    <ul className="divide-y divide-rule">
      {accounts.map((account) => (
        <li key={account.id} className="flex flex-wrap justify-between gap-x-6 py-1.5">
          <span className="font-bold">{account.name}</span>
          <span className="text-soft">
            {account.manager_name}, {account.manager_email}
          </span>
        </li>
      ))}
    </ul>
  );
}

interface Matching {
  matched: { account: Account }[];
  needs_confirmation: { customer_name: string; possible_account: string | null }[];
}

function Result({ call }: { call: ToolCall }) {
  if (!call.result) return null;
  if ("orders" in call.result) return <Orders orders={call.result.orders as Order[]} />;
  if ("accounts" in call.result) return <Accounts accounts={call.result.accounts as Account[]} />;
  if ("matched" in call.result) {
    const { matched, needs_confirmation } = call.result as unknown as Matching;
    return (
      <>
        <Accounts accounts={matched.map((item) => item.account)} />
        {needs_confirmation.map((item) => (
          <p key={item.customer_name} className="border-t border-rule py-1.5 text-wait">
            {item.customer_name}:{" "}
            {item.possible_account
              ? `could be ${item.possible_account}, but a person has to confirm it`
              : "no similar account found"}
          </p>
        ))}
      </>
    );
  }
  if ("on_hand" in call.result) {
    const stock = call.result as Record<string, string | number>;
    return (
      <p>
        {stock.description}. {stock.on_hand} on hand, reordered at {stock.reorder_point}. The
        supplier needs {count(Number(stock.lead_days), "day")}.
      </p>
    );
  }
  return null;
}

function Requests({ requests }: { requests: HttpCall[] }) {
  return (
    <ol className="space-y-1">
      {requests.map((request) => {
        const good = request.status_code !== null && request.status_code < 400;
        return (
          <li key={request.at + request.path + request.attempt} className="flex flex-wrap gap-x-3">
            <span className={`font-bold ${good ? "" : "text-bad"}`}>
              {request.status_code ?? "No answer"}
            </span>
            <span className="break-all">
              {request.method} {request.path}
            </span>
            <span className="text-soft">
              {duration(request.duration_ms)}
              {request.attempt > 1 && `, attempt ${request.attempt}`}
              {request.error && `, ${request.error}`}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** The data a stop returned and the requests behind it, closed until someone asks. */
export function Details({ call }: { call: ToolCall }) {
  const hasResult = !call.writes && call.result !== null;
  if (!hasResult && !call.requests.length) return null;
  return (
    <details className="mt-2 text-[0.95rem]">
      <summary className="w-fit text-soft underline underline-offset-4 hover:text-ink">
        {hasResult ? "Data and requests" : count(call.requests.length, "request")}
      </summary>
      <div className="mt-3 space-y-5 rounded-[4px] bg-ground p-4">
        {hasResult && <Result call={call} />}
        {call.requests.length > 0 && <Requests requests={call.requests} />}
      </div>
    </details>
  );
}
