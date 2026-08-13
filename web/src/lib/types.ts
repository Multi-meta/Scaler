export type PIIType =
  | "FULL_NAME"
  | "EMAIL"
  | "PHONE"
  | "ADDRESS"
  | "COMPANY"
  | "SSN"
  | "CREDIT_CARD"
  | "IP_ADDRESS"
  | "DOB";

export type RedactionSummary = Partial<Record<PIIType, number>>;

export interface RedactionOptions {
  seed: number;
  imageRedaction: "blackout" | "selective";
  enableOcr: boolean;
  enableNer: boolean;
}

export interface RedactionResult {
  summary: RedactionSummary;
  blob: Blob;
  filename: string;
}
