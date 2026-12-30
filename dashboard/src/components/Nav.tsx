"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export const NAV_ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/tasks", label: "Task Library" },
  { href: "/runs", label: "Evaluation Runs" },
  { href: "/demonstrations", label: "Evidence Explorer" },
  { href: "/research", label: "Research Analysis" },
  { href: "/administration", label: "Administration / Policy" },
] as const;

export function Nav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Primary" data-testid="primary-nav">
      <ul className="flex flex-col gap-1 sm:flex-row sm:flex-wrap">
        {NAV_ITEMS.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                data-testid={`nav-${item.href === "/" ? "overview" : item.href.slice(1)}`}
                className={`block rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  active ? "bg-teal-400/15 text-teal-100" : "text-slate-300 hover:bg-slate-700/40 hover:text-white"
                }`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
