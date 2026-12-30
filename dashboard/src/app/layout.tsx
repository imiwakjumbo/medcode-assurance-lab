import Link from "next/link";
import type { Metadata } from "next";
import "./globals.css";
import { Nav } from "@/components/Nav";

export const metadata: Metadata = {
  title: "MedCode Assurance Lab",
  description: "Self-hosted healthcare AI coding evaluation and assurance platform with reproducible, evidence-backed benchmarks.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a href="#main" className="skip-link">
          Skip to main content
        </a>
        <header className="border-b" style={{ borderColor: "var(--line)" }}>
          <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <Link href="/" className="flex items-center gap-3" aria-label="MedCode Assurance Lab home">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/banner-900.png" alt="MedCode Assurance Lab — Healthcare AI Coding Evaluation & Assurance" className="h-10 w-auto rounded" />
            </Link>
            <div className="text-right text-xs muted sm:text-right">
              <div>Restricted release · trusted samples only</div>
              <div className="font-mono text-[11px]">general patch execution: disabled</div>
            </div>
          </div>
          <div className="mx-auto max-w-7xl px-4 pb-3">
            <Nav />
          </div>
        </header>
        <main id="main" className="mx-auto max-w-7xl px-4 py-6" tabIndex={-1}>
          {children}
        </main>
        <footer className="mx-auto max-w-7xl px-4 py-6 text-xs muted">
          Diagnostic scores never change a verdict. Verdicts: PASS · FAIL · CRITICAL_FAIL · INVALID_RUN. Replays are labelled{" "}
          <span className="font-semibold text-sky-200">RECORDED REPLAY</span> and are never new runs. No independent external security
          review has been performed.
        </footer>
      </body>
    </html>
  );
}
