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
    <div className="flex flex-col gap-4 rounded-xl border border-white/60 bg-white/60 backdrop-blur-md p-5 shadow-sm transition-all hover:shadow-md">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200/60 text-left text-slate-500">
            <th className="py-1 font-medium">PII type</th>
            <th className="py-1 text-right font-medium">Count</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(([type, count]) => (
            <tr key={type} className="border-b border-slate-100 last:border-0 hover:bg-white/40 transition-colors">
              <td className="py-2 text-slate-800">{LABELS[type] ?? type}</td>
              <td className="py-2 text-right text-slate-800 font-medium">{count}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-slate-200 font-semibold">
            <td className="py-3 text-slate-800">Total</td>
            <td className="py-3 text-right text-slate-800">{total}</td>
          </tr>
        </tfoot>
      </table>

      <button
        onClick={download}
        className="flex h-11 w-full items-center justify-center rounded-full px-5 text-sm font-semibold text-white transition-all duration-300 hover:scale-[1.02] shadow-md"
        style={{
          background: "linear-gradient(to right, #3b82f6, #6366f1)",
        }}
      >
        Download redacted .docx
      </button>
    </div>
  );
}
