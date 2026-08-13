"use client";

import type { RedactionOptions } from "@/lib/types";

interface OptionsPanelProps {
  options: RedactionOptions;
  onChange: (options: RedactionOptions) => void;
  disabled?: boolean;
}

export default function OptionsPanel({ options, onChange, disabled }: OptionsPanelProps) {
  return (
    <div className="flex flex-col gap-4 rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <div className="flex items-center justify-between gap-4">
        <label htmlFor="seed" className="text-sm font-medium text-black dark:text-zinc-50">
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
          className="w-24 rounded-md border border-zinc-300 bg-white px-2 py-1 text-sm text-black dark:border-zinc-700 dark:bg-black dark:text-zinc-50"
        />
      </div>

      <div className="flex items-center justify-between gap-4">
        <label htmlFor="image-redaction" className="text-sm font-medium text-black dark:text-zinc-50">
          Image redaction mode
        </label>
        <select
          id="image-redaction"
          value={options.imageRedaction}
          disabled={disabled}
          onChange={(e) =>
            onChange({ ...options, imageRedaction: e.target.value as RedactionOptions["imageRedaction"] })
          }
          className="rounded-md border border-zinc-300 bg-white px-2 py-1 text-sm text-black dark:border-zinc-700 dark:bg-black dark:text-zinc-50"
        >
          <option value="blackout">Blackout (safest)</option>
          <option value="selective">Selective</option>
        </select>
      </div>

      {options.imageRedaction === "selective" && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300">
          ⚠️ Selective mode is best-effort, NOT leak-proof, and requires human review of the
          output — especially for photographed ID cards.
        </p>
      )}

      <div className="flex items-center justify-between gap-4">
        <label htmlFor="enable-ocr" className="text-sm font-medium text-black dark:text-zinc-50">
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
        <label htmlFor="enable-ner" className="text-sm font-medium text-black dark:text-zinc-50">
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
