"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useSWRConfig } from "swr";
import { LineNames, Stop, Terminus } from "@/components/map";
import { Button, Field, field, LineSign, Problem } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";
import type { CallStatus, SystemId } from "@/lib/types";

const DEMO = [
  ["Leela", "leela@northline.example", "Asks questions"],
  ["Marcus", "marcus@northline.example", "Also approves actions"],
  ["Asha", "asha@northline.example", "Also manages connections"],
] as const;

const ROUTE: [SystemId, CallStatus, string][] = [
  ["erp", "done", "Four orders will arrive late"],
  ["crm", "done", "Priya looks after two of them"],
  ["mail", "proposed", "Email to Priya, waiting for you"],
];

export default function Login() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { data: health } = useApi<{ demo: boolean }>("/health");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function signIn(event?: FormEvent, demo?: string) {
    event?.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      const body = demo ? { email: demo, password: "switchyard-demo" } : { email, password };
      await api("/auth/login", "POST", body);
      await mutate(() => true, undefined, { revalidate: false }); // drop the last user's data
      router.push("/");
    } catch (error) {
      setProblem((error as ApiError).message);
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto grid min-h-dvh max-w-6xl content-center gap-x-20 gap-y-14 px-4 py-10 sm:px-8 lg:grid-cols-[1.35fr_1fr]">
      <section>
        <p className="text-2xl font-black tracking-tight">Switchyard</p>
        <h1 className="mt-8 max-w-xl text-4xl sm:text-6xl">
          One question, as many systems as it takes
        </h1>
        <p className="mt-5 max-w-lg text-lg text-soft">
          One question can need the ERP, the CRM and your mailbox. The agent finds the way between
          them and stops for your approval before it changes anything.
        </p>
        <div className="mt-10">
          <LineNames />
          <ol>
            <Terminus>
              <p className="font-bold">Whose orders are late, and who should know?</p>
            </Terminus>
            {ROUTE.map(([system, status, text]) => (
              <Stop key={system} system={system} status={status}>
                <p className="flex flex-wrap items-center gap-2.5 pt-0.5">
                  <LineSign system={system} />
                  <span>{text}</span>
                </p>
              </Stop>
            ))}
          </ol>
        </div>
      </section>
      <section className="lg:pt-16">
        <h2 className="text-2xl">Sign in</h2>
        <form onSubmit={signIn} className="mt-5 space-y-4">
          <Field name="Email">
            <input
              className={field}
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </Field>
          <Field name="Password">
            <input
              className={field}
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
          <Problem>{problem}</Problem>
          <Button tone="primary" type="submit" disabled={busy} className="w-full">
            Sign in
          </Button>
        </form>
        {health?.demo && (
          <>
            <h3 className="mt-10 text-lg">Or use a demo account</h3>
            <ul className="mt-2 divide-y divide-rule border-y border-rule">
              {DEMO.map(([name, address, role]) => (
                <li key={address}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => signIn(undefined, address)}
                    className="flex min-h-12 w-full items-center justify-between gap-4 pt-0.5 text-left hover:bg-ground"
                  >
                    <span className="font-bold">{name}</span>
                    <span className="text-soft">{role}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </main>
  );
}
