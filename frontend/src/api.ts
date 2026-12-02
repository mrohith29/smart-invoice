import { actorHeaders } from "./session";
import type { InvoiceRecord, InvoiceStatus, InvoiceSummary } from "./types";

const BASE = "/api";

/** Unwrap a response, preferring FastAPI's `detail` for the error message. */
async function unwrap<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;

  let detail: string | undefined;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // Non-JSON error body; fall through to the status-based message.
  }
  throw new Error(detail ?? `Request failed (${response.status})`);
}

function jsonHeaders(): Record<string, string> {
  return { "Content-Type": "application/json", ...actorHeaders() };
}

/** POST a workflow action with a JSON body. */
async function act(
  id: string,
  action: string,
  body: Record<string, unknown>,
): Promise<InvoiceRecord> {
  return unwrap<InvoiceRecord>(
    await fetch(`${BASE}/invoices/${id}/${action}`, {
      method: "POST",
      headers: jsonHeaders(),
      body: JSON.stringify(body),
    }),
  );
}

export const api = {
  async upload(file: File): Promise<InvoiceRecord> {
    const form = new FormData();
    form.append("file", file);
    // No Content-Type: the browser sets the multipart boundary itself.
    return unwrap<InvoiceRecord>(
      await fetch(`${BASE}/invoices`, {
        method: "POST",
        headers: actorHeaders(),
        body: form,
      }),
    );
  },

  async list(status?: InvoiceStatus): Promise<InvoiceSummary[]> {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return unwrap<InvoiceSummary[]>(
      await fetch(`${BASE}/invoices${query}`, { headers: actorHeaders() }),
    );
  },

  async get(id: string): Promise<InvoiceRecord> {
    return unwrap<InvoiceRecord>(
      await fetch(`${BASE}/invoices/${id}`, { headers: actorHeaders() }),
    );
  },

  /** The stored upload, for the preview pane. */
  async document(id: string): Promise<Blob> {
    const response = await fetch(`${BASE}/invoices/${id}/document`, {
      headers: actorHeaders(),
    });
    if (!response.ok) throw new Error(`No document (${response.status})`);
    return response.blob();
  },

  async correct(
    id: string,
    fields: Record<string, unknown>,
  ): Promise<InvoiceRecord> {
    return unwrap<InvoiceRecord>(
      await fetch(`${BASE}/invoices/${id}`, {
        method: "PATCH",
        headers: jsonHeaders(),
        body: JSON.stringify({ fields }),
      }),
    );
  },

  /** Clerk hands the invoice to an approver. A blocked one needs a note. */
  submit(id: string, note?: string): Promise<InvoiceRecord> {
    return act(id, "submit", { note: note ?? null });
  },

  /** Approver releases it for payment. A blocked one needs a written reason. */
  approve(id: string, overrideReason?: string): Promise<InvoiceRecord> {
    return act(id, "approve", { override_reason: overrideReason ?? null });
  },

  /** Approver sends it back to the clerk rather than editing it. */
  returnToClerk(id: string, reason: string): Promise<InvoiceRecord> {
    return act(id, "return", { reason });
  },

  reject(id: string, reason: string): Promise<InvoiceRecord> {
    return act(id, "reject", { reason });
  },
};
