import type { ReactNode } from "react";
import type { CallStatus, SystemId } from "@/lib/types";
import { LINES } from "./ui";

/*
 * A run as a line map, read from top to bottom. The dark line is the agent. Each tool call is a
 * stop on the line of the system it goes to. How the branch is drawn says how far the call got.
 */
const ORDER: SystemId[] = ["crm", "erp", "mail", "chat"];
const GAP = 40;
const WIDTH = GAP * (ORDER.length + 1);
const AGENT = GAP / 2;
const laneOf = (system: SystemId) => AGENT + GAP * (ORDER.indexOf(system) + 1);
const percent = (x: number) => `${(x / WIDTH) * 100}%`;
const column = "relative w-[125px] shrink-0 self-stretch sm:w-[200px]";

function Lanes({ start, end }: { start?: boolean; end?: boolean }) {
  return (
    <>
      {!start &&
        !end &&
        ORDER.map((system) => (
          <span
            key={system}
            aria-hidden
            className={`absolute inset-y-0 w-0.5 -translate-x-1/2 opacity-20 ${LINES[system].fill}`}
            style={{ left: percent(laneOf(system)) }}
          />
        ))}
      <span
        aria-hidden
        className="absolute w-1.5 -translate-x-1/2 bg-ink sm:w-2"
        style={{
          left: percent(AGENT),
          top: start ? 16 : 0,
          bottom: end ? "auto" : 0,
          height: end ? 16 : undefined,
        }}
      />
    </>
  );
}

export function LineNames() {
  return (
    <div className="flex" aria-hidden>
      <div className={`${column} hidden h-7 text-xs font-extrabold sm:block`}>
        <span className="absolute -translate-x-1/2" style={{ left: percent(AGENT) }}>
          Agent
        </span>
        {ORDER.map((system) => (
          <span
            key={system}
            className="absolute -translate-x-1/2"
            style={{ left: percent(laneOf(system)) }}
          >
            {LINES[system].name}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Terminus({ end, children }: { end?: boolean; children: ReactNode }) {
  return (
    <li className="flex gap-4 sm:gap-6">
      <div className={column}>
        <Lanes start={!end} end={end} />
        <span
          aria-hidden
          className="absolute top-1 h-2.5 w-8 -translate-x-1/2 rounded-[2px] bg-ink"
          style={{ left: percent(AGENT), top: 11 }}
        />
      </div>
      <div className="min-w-0 flex-1 pt-1 pb-8">{children}</div>
    </li>
  );
}

export function Stop({
  system,
  status,
  children,
}: {
  system: SystemId;
  status: CallStatus;
  children: ReactNode;
}) {
  const x = laneOf(system);
  const { stroke, css } = LINES[system];
  const planned = status === "proposed" || status === "approved";
  const returned = status === "done";
  const out = `M${AGENT} 0 q0 12 12 12 H${x - 12} q12 0 12 12 V32`;
  const back = `M${x} 32 V40 q0 12 -12 12 H${AGENT + 12} q-12 0 -12 12`;
  return (
    <li className="flex gap-4 sm:gap-6">
      <div className={column}>
        <Lanes />
        <svg viewBox={`0 0 ${WIDTH} 68`} className="relative w-full" fill="none" aria-hidden>
          {status !== "rejected" && (
            <path
              d={out}
              className={stroke}
              strokeWidth="6"
              strokeDasharray={planned ? "6 5" : undefined}
            />
          )}
          {returned && <path d={back} className={stroke} strokeWidth="6" />}
          {status === "running" && (
            <circle cx={x} cy="32" r="14" fill={css} className="arriving" opacity="0.25" />
          )}
          <circle
            cx={x}
            cy="32"
            r="8"
            fill="white"
            stroke={status === "rejected" ? "var(--color-soft)" : css}
            strokeWidth="4.5"
            strokeDasharray={status === "rejected" ? "4 4" : undefined}
          />
          {(status === "failed" || status === "rejected") && (
            <path
              d={`M${x - 4} 28 l8 8 m0 -8 l-8 8`}
              stroke={status === "failed" ? "var(--color-bad)" : "var(--color-soft)"}
              strokeWidth="3"
            />
          )}
        </svg>
      </div>
      <div className="min-w-0 flex-1 pt-3 pb-7 sm:pt-4">{children}</div>
    </li>
  );
}
