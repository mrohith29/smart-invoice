/** Shared formatting helpers. */

const SYMBOLS: Record<string, string> = { GBP: "£", EUR: "€", USD: "$" };

export function formatMoney(
  value: number | null,
  currency: string | null,
): string {
  if (value === null || value === undefined) return "—";
  const code = (currency ?? "").toUpperCase().trim();
  const amount = value.toLocaleString("en-GB", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const symbol = SYMBOLS[code];
  if (symbol) return `${symbol}${amount}`;
  return code ? `${amount} ${code}` : amount;
}

export function formatTimestamp(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Field value -> input string. Keeps nulls as empty rather than "null". */
export function toInputValue(value: unknown): string {
  if (value === null || value === undefined) return "";
  return String(value);
}
