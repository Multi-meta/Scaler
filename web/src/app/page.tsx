"use client";

import { useState } from "react";
import FileDropzone from "@/components/FileDropzone";
import OptionsPanel from "@/components/OptionsPanel";
import ProgressState from "@/components/ProgressState";
import ResultsTable from "@/components/ResultsTable";
import { redactDocument } from "@/lib/api";
import type { RedactionOptions, RedactionResult } from "@/lib/types";

const DEFAULT_OPTIONS: RedactionOptions = {
  seed: 42,
  imageRedaction: "blackout",
  enableOcr: true,
  enableNer: true,
};

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [options, setOptions] = useState<RedactionOptions>(DEFAULT_OPTIONS);
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RedactionResult | null>(null);

  async function handleRedact() {
    if (!file) return;
    setStatus("loading");
    setError(null);
    setResult(null);
    try {
      const redacted = await redactDocument(file, options);
      setResult(redacted);
      setStatus("idle");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Redaction failed");
      setStatus("error");
    }
  }

  const isLoading = status === "loading";

  return (
    <div className="flex flex-col flex-1 items-center bg-zinc-50 font-sans dark:bg-black">
      <main className="flex w-full max-w-xl flex-col gap-6 px-6 py-16">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold tracking-tight text-black dark:text-zinc-50">
            PII Redaction
          </h1>
          <p className="text-sm text-zinc-500">
            Upload a .docx file. PII is replaced with realistic fake data before you get it back
            — no document text ever leaves the server unredacted.
          </p>
        </div>

        <FileDropzone file={file} onFileSelected={setFile} disabled={isLoading} />

        <OptionsPanel options={options} onChange={setOptions} disabled={isLoading} />

        <button
          onClick={handleRedact}
          disabled={!file || isLoading}
          className="flex h-12 w-full items-center justify-center rounded-full bg-foreground px-5 text-base font-medium text-background transition-colors hover:bg-[#383838] disabled:cursor-not-allowed disabled:opacity-40 dark:hover:bg-[#ccc]"
        >
          Redact document
        </button>

        {isLoading && <ProgressState />}

        {error && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">
            {error}
          </p>
        )}

        {result && <ResultsTable result={result} />}
      </main>
    </div>
  );
}
