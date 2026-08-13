"use client";

import type { RedactionResult } from "@/lib/types";

interface ResultsTableProps {
  result: RedactionResult;
}

const LABELS: Record<string, string> = {
  FULL_NAME: "Full name",
  EMAIL: "Email",
  PHONE: "Phone",
  ADDRESS: "Address",
  COMPANY: "Company",
  SSN: "SSN",
  CREDIT_CARD: "Credit card",
  IP_ADDRESS: "IP address",
  DOB: "Date of birth",
};

export default function ResultsTable({ result }: ResultsTableProps) {
  const entries = Object.entries(result.summary).filter(([, count]) => (count ?? 0) > 0);
  const total = entries.reduce((sum, [, count]) => sum + (count ?? 0), 0);

  function download() {
    const url = URL.createObjectURL(result.blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = result.filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="flex flex-col gap-4 rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
            <th className="py-1 font-medium">PII type</th>
            <th className="py-1 text-right font-medium">Count</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(([type, count]) => (
            <tr key={type} className="border-b border-zinc-100 last:border-0 dark:border-zinc-900">
              <td className="py-1.5 text-black dark:text-zinc-50">{LABELS[type] ?? type}</td>
              <td className="py-1.5 text-right text-black dark:text-zinc-50">{count}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-zinc-200 font-medium dark:border-zinc-800">
            <td className="py-1.5 text-black dark:text-zinc-50">Total</td>
            <td className="py-1.5 text-right text-black dark:text-zinc-50">{total}</td>
          </tr>
        </tfoot>
      </table>

      <button
        onClick={download}
        className="flex h-11 w-full items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838] dark:hover:bg-[#ccc]"
      >
        Download redacted .docx
      </button>
    </div>
  );
}
