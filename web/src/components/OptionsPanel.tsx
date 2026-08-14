"use client";

import type { RedactionOptions } from "@/lib/types";

interface OptionsPanelProps {
  options: RedactionOptions;
  onChange: (options: RedactionOptions) => void;
  disabled?: boolean;
}

export default function OptionsPanel({ options, onChange, disabled }: OptionsPanelProps) {
  return (
    <div className="flex flex-col gap-4 rounded-xl border border-white/60 bg-white/60 backdrop-blur-md shadow-sm p-5 transition-all hover:shadow-md">
      <div className="flex items-center justify-between gap-4">
        <label htmlFor="seed" className="text-sm font-medium text-slate-800">
          Seed
          <span className="block text-xs font-normal text-zinc-500">
            Fixed seed keeps fake replacements reproducible
          </span>
        </label>
        <input
          id="seed"
          type="number"
          value={options.seed}
          disabled={disabled}
          onChange={(e) => onChange({ ...options, seed: Number(e.target.value) })}
          className="w-24 rounded-md border border-slate-200 bg-white/80 px-2 py-1 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
        />
      </div>

      <div className="flex items-center justify-between gap-4">
        <label htmlFor="image-redaction" className="text-sm font-medium text-slate-800">
          Image redaction mode
        </label>
        <select
          id="image-redaction"
          value={options.imageRedaction}
          disabled={disabled}
          onChange={(e) =>
            onChange({ ...options, imageRedaction: e.target.value as RedactionOptions["imageRedaction"] })
          }
          className="rounded-md border border-slate-200 bg-white/80 px-2 py-1 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
        >
          <option value="blackout">Blackout (safest)</option>
          <option value="selective">Selective</option>
        </select>
      </div>

      {options.imageRedaction === "selective" && (
        <p className="rounded-md bg-amber-50/80 px-3 py-2 text-xs text-amber-800 border border-amber-200 shadow-sm backdrop-blur-sm">
          ⚠️ Selective mode is best-effort, NOT leak-proof, and requires human review of the
          output — especially for photographed ID cards.
        </p>
      )}

      <div className="flex items-center justify-between gap-4">
        <label htmlFor="enable-ocr" className="text-sm font-medium text-slate-800">
          Detect PII in images (OCR)
        </label>
        <input
          id="enable-ocr"
          type="checkbox"
          checked={options.enableOcr}
          disabled={disabled}
          onChange={(e) => onChange({ ...options, enableOcr: e.target.checked })}
          className="h-4 w-4"
        />
      </div>

      <div className="flex items-center justify-between gap-4">
        <label htmlFor="enable-ner" className="text-sm font-medium text-slate-800">
          Detect names / companies / addresses (NER)
        </label>
        <input
          id="enable-ner"
          type="checkbox"
          checked={options.enableNer}
          disabled={disabled}
          onChange={(e) => onChange({ ...options, enableNer: e.target.checked })}
          className="h-4 w-4"
        />
      </div>
    </div>
  );
}
