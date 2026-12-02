import { useId } from "react";

import type { EditableField, FieldConfidence, FieldState } from "../types";
import { FieldStateChip } from "./StatusBits";

export const FIELD_DEFS: {
  name: EditableField;
  label: string;
  numeric?: boolean;
  hint?: string;
}[] = [
  { name: "vendor_name", label: "Supplier" },
  { name: "vendor_vat_number", label: "VAT number" },
  { name: "vendor_address", label: "Supplier address" },
  { name: "invoice_number", label: "Invoice number" },
  { name: "purchase_order_number", label: "Purchase order" },
  {
    name: "invoice_date",
    label: "Invoice date",
    hint: "As printed on the document",
  },
  { name: "due_date", label: "Due date" },
  { name: "currency", label: "Currency" },
  { name: "subtotal", label: "Subtotal (net)", numeric: true },
  { name: "tax_amount", label: "VAT", numeric: true },
  { name: "total_amount", label: "Total payable", numeric: true },
];

interface Props {
  draft: Record<string, string>;
  fieldStates: Record<string, FieldState>;
  confidences: FieldConfidence[];
  disabled: boolean;
  onChange: (field: EditableField, value: string) => void;
}

/** Every field is editable: the model proposes, the clerk decides. Edits are
 *  sent back and re-validated, so fixing a total clears its blocker. */
export default function FieldGrid({
  draft,
  fieldStates,
  confidences,
  disabled,
  onChange,
}: Props) {
  const idPrefix = useId();
  const byField = new Map(confidences.map((entry) => [entry.field, entry]));

  return (
    <div className="fields">
      {FIELD_DEFS.map((def) => {
        const state = fieldStates[def.name] ?? "ok";
        const confidence = byField.get(def.name);
        const inputId = `${idPrefix}-${def.name}`;
        const describedBy = confidence ? `${inputId}-source` : undefined;

        return (
          <div
            key={def.name}
            className={`field${state === "review" ? " field--flagged" : ""}`}
          >
            <div className="field__head">
              <label className="field__label" htmlFor={inputId}>
                {def.label}
              </label>
              <FieldStateChip state={state} />
            </div>
            <input
              id={inputId}
              type="text"
              inputMode={def.numeric ? "decimal" : undefined}
              value={draft[def.name] ?? ""}
              disabled={disabled}
              aria-describedby={describedBy}
              onChange={(event) => onChange(def.name, event.target.value)}
            />
            {confidence ? (
              <span className="field__source" id={describedBy}>
                Read as “{confidence.source_text}” · model confidence{" "}
                {Math.round(confidence.confidence * 100)}%
              </span>
            ) : def.hint ? (
              <span className="field__source">{def.hint}</span>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
