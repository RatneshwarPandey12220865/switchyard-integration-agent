"use client";

import {
  Ban,
  Check,
  CircleDashed,
  CirclePause,
  LoaderCircle,
  OctagonAlert,
  type LucideIcon,
} from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { RunStatus, SystemId } from "@/lib/types";

export const LINES: Record<SystemId, { name: string; fill: string; stroke: string; css: string }> =
  {
    crm: { name: "CRM", fill: "bg-crm", stroke: "stroke-crm", css: "var(--color-crm)" },
    erp: { name: "ERP", fill: "bg-erp", stroke: "stroke-erp", css: "var(--color-erp)" },
    mail: { name: "Mail", fill: "bg-mail", stroke: "stroke-mail", css: "var(--color-mail)" },
    chat: { name: "Chat", fill: "bg-chat", stroke: "stroke-chat", css: "var(--color-chat)" },
  };

/** The sign of a line: its colour and its name, always together. */
export function LineSign({ system, large }: { system: SystemId; large?: boolean }) {
  const line = LINES[system];
  return (
    <span
      className={`inline-grid place-items-center rounded-[3px] font-extrabold text-white ${line.fill} ${
        large ? "h-9 min-w-16 px-3 pt-1 text-xl" : "h-5 min-w-10 px-1.5 pt-0.5 text-xs"
      }`}
    >
      {line.name}
    </span>
  );
}

const STATUS: Record<RunStatus, [string, LucideIcon, string]> = {
  queued: ["Queued", CircleDashed, "text-soft"],
  running: ["Working", LoaderCircle, "text-crm"],
  waiting: ["Needs a decision", CirclePause, "text-wait"],
  succeeded: ["Done", Check, "text-mail"],
  failed: ["Failed", OctagonAlert, "text-bad"],
  cancelled: ["Cancelled", Ban, "text-soft"],
};

export function Status({ value }: { value: RunStatus }) {
  const [name, Icon, colour] = STATUS[value];
  return (
    <span className={`inline-flex items-center gap-1.5 font-bold whitespace-nowrap ${colour}`}>
      <Icon size={17} strokeWidth={2.75} aria-hidden />
      {name}
    </span>
  );
}

const BUTTON = {
  primary: "bg-ink text-white hover:bg-[#2b3466]",
  plain: "border-2 border-rule bg-paper hover:border-ink",
  quiet: "text-soft underline underline-offset-4 hover:text-ink",
};

export function Button({
  tone = "plain",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: keyof typeof BUTTON }) {
  return (
    <button
      type="button"
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-[4px] px-5 pt-0.5 font-bold disabled:opacity-50 ${BUTTON[tone]} ${className}`}
      {...props}
    />
  );
}

export const field =
  "w-full rounded-[4px] border-2 border-rule bg-paper px-3 pt-2.5 pb-2 placeholder:text-soft focus:border-ink focus:outline-none";

export function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block font-bold">{name}</span>
      {children}
    </label>
  );
}

export function Problem({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="flex gap-2 rounded-[4px] bg-bad-wash px-3 py-2.5 text-bad">
      <OctagonAlert size={18} className="mt-0.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-8">
      <h1 className="text-4xl">{title}</h1>
      {children && <p className="mt-2 max-w-2xl text-lg text-soft">{children}</p>}
    </header>
  );
}

export function Loading() {
  return (
    <p role="status" className="py-16 text-soft">
      Loading
    </p>
  );
}
