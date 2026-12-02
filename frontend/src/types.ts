/** Mirrors `app/schemas/invoice.py`. Kept hand-written and small rather than
 *  generated, so the shapes a reviewer reads here match the backend exactly. */

export type Severity = "info" | "warning" | "blocker";
export type Verdict = "safe_to_approve" | "needs_review" | "blocked";
export type FieldState = "ok" | "review" | "missing";
export type InvoiceStatus =
  | "pending"
  | "awaiting_approval"
  | "approved"
  | "rejected";
export type Role = "clerk" | "admin";
export type WorkflowAction =
  | "correct"
  | "submit"
  | "approve"
  | "reject"
  | "return";
export type DocumentType = "invoice" | "credit_note" | "other";
export type DuplicateKind =
  | "identical_file"
  | "same_invoice_number"
  | "near_match";

export interface LineItem {
  description: string;
  quantity: number | null;
  unit_price: number | null;
  amount: number | null;
}

export interface FieldConfidence {
  field: string;
  confidence: number;
  source_text: string;
}

export interface ExtractedInvoice {
  document_type: DocumentType;
  vendor_name: string | null;
  vendor_vat_number: string | null;
  vendor_address: string | null;
  invoice_number: string | null;
  purchase_order_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string | null;
  line_items: LineItem[];
  subtotal: number | null;
  tax_amount: number | null;
  total_amount: number | null;
  field_confidences: FieldConfidence[];
  extraction_notes: string | null;
}

export interface Check {
  code: string;
  severity: Severity;
  message: string;
  fields: string[];
}

export interface ValidationReport {
  verdict: Verdict;
  checks: Check[];
  field_states: Record<string, FieldState>;
}

export interface DuplicateMatch {
  kind: DuplicateKind;
  invoice_id: string;
  message: string;
  vendor_name: string | null;
  invoice_number: string | null;
  total_amount: number | null;
  invoice_date: string | null;
  status: InvoiceStatus | null;
  processed_at: string | null;
}

export interface Correction {
  field: string;
  previous: unknown;
  new: unknown;
  at: string;
  by: string | null;
}

export interface WorkflowEvent {
  action: WorkflowAction;
  role: Role;
  actor: string;
  at: string;
  from_status: InvoiceStatus;
  to_status: InvoiceStatus;
  reason: string | null;
}

export interface ExtractionMeta {
  provider_model: string;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  attempts: number;
}

export interface InvoiceRecord {
  id: string;
  filename: string;
  content_type: string;
  file_sha256: string;
  extracted: ExtractedInvoice;
  validation: ValidationReport;
  duplicates: DuplicateMatch[];
  status: InvoiceStatus;
  corrections: Correction[];
  events: WorkflowEvent[];
  extraction: ExtractionMeta;
  created_at: string;
  submitted_by: string | null;
  submitted_at: string | null;
  approved_by: string | null;
  approved_at: string | null;
  override_reason: string | null;
}

export interface InvoiceSummary {
  id: string;
  filename: string;
  vendor_name: string | null;
  invoice_number: string | null;
  total_amount: number | null;
  currency: string | null;
  invoice_date: string | null;
  verdict: Verdict;
  status: InvoiceStatus;
  created_at: string;
}

/** The editable scalar fields, in the order a clerk reads an invoice. */
export type EditableField =
  | "vendor_name"
  | "vendor_vat_number"
  | "vendor_address"
  | "invoice_number"
  | "purchase_order_number"
  | "invoice_date"
  | "due_date"
  | "currency"
  | "subtotal"
  | "tax_amount"
  | "total_amount";
