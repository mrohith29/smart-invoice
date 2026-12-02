import { formatMoney } from "../format";
import type { LineItem } from "../types";

interface Props {
  items: LineItem[];
  currency: string | null;
}

/** Line items are read-only here: correcting a breakdown is a bigger job than
 *  this tool needs to do, and the clerk can still fix the totals that matter
 *  for payment. Listed as a known limit in the README. */
export default function LineItemsTable({ items, currency }: Props) {
  if (items.length === 0) {
    return <p className="muted small">No line items were found on this document.</p>;
  }

  const summed = items.reduce((total, item) => total + (item.amount ?? 0), 0);

  return (
    <table>
      <caption className="visually-hidden">
        Line items read from the invoice
      </caption>
      <thead>
        <tr>
          <th scope="col">Description</th>
          <th scope="col" className="numeric">
            Qty
          </th>
          <th scope="col" className="numeric">
            Unit price
          </th>
          <th scope="col" className="numeric">
            Amount
          </th>
        </tr>
      </thead>
      <tbody>
        {items.map((item, index) => (
          <tr key={`${item.description}-${index}`}>
            <td>{item.description || <span className="muted">—</span>}</td>
            <td className="numeric">{item.quantity ?? "—"}</td>
            <td className="numeric">{formatMoney(item.unit_price, currency)}</td>
            <td className="numeric">{formatMoney(item.amount, currency)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td colSpan={3}>
            <strong>Line items add up to</strong>
          </td>
          <td className="numeric">
            <strong>{formatMoney(summed, currency)}</strong>
          </td>
        </tr>
      </tfoot>
    </table>
  );
}
