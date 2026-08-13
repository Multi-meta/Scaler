import type { RedactionOptions, RedactionResult, RedactionSummary } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL!;

export async function redactDocument(
  file: File,
  opts: RedactionOptions,
): Promise<RedactionResult> {
  const body = new FormData();
  body.append("file", file);
  body.append("seed", String(opts.seed));
  body.append("image_redaction", opts.imageRedaction);
  body.append("enable_ocr", String(opts.enableOcr));
  body.append("enable_ner", String(opts.enableNer));

  const res = await fetch(`${API_URL}/api/redact`, { method: "POST", body });

  if (!res.ok) {
    const detail = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(detail.error ?? detail.detail ?? "Redaction failed");
  }

  // Readable only because the API sets expose_headers (see api/main.py).
  const raw = res.headers.get("X-Redaction-Summary");
  const summary: RedactionSummary = raw ? JSON.parse(raw) : {};

  return { summary, blob: await res.blob(), filename: `redacted_${file.name}` };
}
