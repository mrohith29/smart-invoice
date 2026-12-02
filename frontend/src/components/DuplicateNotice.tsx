import { formatMoney, formatTimestamp } from "../format";
import type { DuplicateMatch } from "../types";

const KIND_HEADING: Record<DuplicateMatch["kind"], string> = {
  identical_file: "This exact file has been uploaded before",
  same_invoice_number: "This invoice number has been processed before",
  near_match: "This looks like an invoice already processed",
};

interface Props {
  duplicates: DuplicateMatch[];
  onOpen: (invoiceId: string) => void;
}

/** The feature the brief is really asking for: the invoice that almost got
 *  paid twice. Shown above the fields, with the prior invoice named. */
export default function DuplicateNotice({ duplicates, onOpen }: Props) {
  if (duplicates.length === 0) return null;

  return (
    <>
      {duplicates.map((match) => (
        <div
          key={`${match.kind}-${match.invoice_id}`}
          className={`banner ${match.kind === "near_match" ? "tone-warn" : "tone-block"}`}
        >
          <span className="banner__icon" aria-hidden="true">
            {match.kind === "near_match" ? "!" : "✕"}
          </span>
          <div>
            <h2>{KIND_HEADING[match.kind]}</h2>
            <p>{match.message}</p>
            <p className="small" style={{ marginTop: "0.35rem" }}>
              Previously:{" "}
              {match.invoice_number ?? "no invoice number"} ·{" "}
              {match.vendor_name ?? "unknown supplier"} ·{" "}
              {formatMoney(match.total_amount, null)} · processed{" "}
              {formatTimestamp(match.processed_at)}
            </p>
            <button
              type="button"
              style={{ marginTop: "0.5rem" }}
              onClick={() => onOpen(match.invoice_id)}
            >
              Open the earlier invoice
            </button>
          </div>
        </div>
      ))}
    </>
  );
}
