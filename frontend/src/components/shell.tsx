"use client";

import { LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, type ReactNode } from "react";
import { api, useApi } from "@/lib/api";
import type { Me, Run } from "@/lib/types";
import { Loading, Problem } from "./ui";

const STOPS = [
  ["/", "Ask"],
  ["/connections", "Connections"],
  ["/matches", "Matches"],
  ["/events", "Events"],
] as const;

const MeContext = createContext<Me | null>(null);

export function useMe(): Me {
  const me = useContext(MeContext);
  if (!me) throw new Error("useMe needs Shell above it");
  return me;
}

export const useCan = (permission: string) => useMe().permissions.includes(permission);

async function signOut() {
  await api("/auth/logout", "POST");
  window.location.replace("/login");
}

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { data: me, error } = useApi<Me>("/auth/me");
  const { data: waiting } = useApi<Run[]>(me ? "/runs?status=waiting" : null, {
    refreshInterval: 5000,
  });
  if (!me)
    return <div className="p-8">{error ? <Problem>{error.message}</Problem> : <Loading />}</div>;
  const here = (href: string) =>
    href === "/" ? path === "/" || path.startsWith("/runs") : path.startsWith(href);

  return (
    <MeContext value={me}>
      <header className="mx-auto max-w-6xl px-4 pt-5 sm:px-8">
        <div className="flex items-center justify-between gap-4">
          <Link href="/" className="text-2xl font-black tracking-tight">
            Switchyard
          </Link>
          <div className="flex items-center gap-1 text-right leading-tight">
            <p>
              <span className="font-bold">{me.name}</span>
              <span className="block text-sm text-soft capitalize">{me.role}</span>
            </p>
            <button
              type="button"
              onClick={signOut}
              aria-label="Sign out"
              title="Sign out"
              className="grid size-11 place-items-center text-soft hover:text-ink"
            >
              <LogOut size={20} />
            </button>
          </div>
        </div>
        {/* The navigation is a line with a stop for every page. */}
        <nav aria-label="Main" className="relative mt-4">
          <span aria-hidden className="absolute inset-x-0 top-[9px] h-1.5 bg-ink" />
          <ul className="relative grid grid-cols-4 sm:flex sm:gap-16 sm:pl-6">
            {STOPS.map(([href, name]) => (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={here(href) ? "page" : undefined}
                  className="group flex min-h-14 flex-col items-center gap-1.5 text-sm text-soft hover:text-ink aria-[current]:font-extrabold aria-[current]:text-ink sm:text-base"
                >
                  <span
                    aria-hidden
                    className="mt-0.5 size-5 rounded-full border-4 border-ink bg-paper group-aria-[current]:bg-erp"
                  />
                  <span className="whitespace-nowrap">
                    {name}
                    {href === "/" && !!waiting?.length && (
                      <span className="ml-1.5 rounded-[3px] bg-wait-wash px-1.5 pt-0.5 text-sm font-extrabold text-wait">
                        {waiting.length}
                        <span className="sr-only"> waiting for a decision</span>
                      </span>
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8 sm:py-10">{children}</main>
    </MeContext>
  );
}
