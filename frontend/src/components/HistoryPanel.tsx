import { formatMoney, formatTimestamp } from "../format";
import type { InvoiceSummary } from "../types";
import { StatusChip, VerdictChip } from "./StatusBits";

interface Props {
  title: string;
  emptyMessage: string;
  items: InvoiceSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
}

/** One queue of invoices: whichever the sidebar has selected.
 *
 *  Unfiltered, it doubles as the duplicate ledger -- this is what new uploads
 *  are checked against, so showing it makes the duplicate warnings
 *  explicable. Filtered, it is a worklist, which is why the count is in the
 *  heading: "Waiting for you (3)" is the thing a clerk needs to see.
 */
export default function HistoryPanel({
  title,
  emptyMessage,
  items,
  activeId,
  onSelect,
}: Props) {
  return (
    <section className="card" aria-labelledby="history-heading">
      <h2 className="card__title" id="history-heading">
        {title} ({items.length})
      </h2>
      {items.length === 0 ? (
        <p className="muted small">{emptyMessage}</p>
      ) : (
        <ul className="history">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onSelect(item.id)}
                aria-current={item.id === activeId ? "true" : undefined}
                style={
                  item.id === activeId
                    ? { borderColor: "var(--accent)", borderWidth: 2 }
                    : undefined
                }
              >
                <span className="history__top">
                  <span>{item.invoice_number ?? item.filename}</span>
                  <span>{formatMoney(item.total_amount, item.currency)}</span>
                </span>
                <span className="history__meta">
                  {item.vendor_name ?? "Unknown supplier"} ·{" "}
                  {formatTimestamp(item.created_at)}
                </span>
                <span style={{ display: "flex", gap: "0.35rem", marginTop: "0.15rem" }}>
                  <VerdictChip verdict={item.verdict} />
                  <StatusChip status={item.status} />
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
