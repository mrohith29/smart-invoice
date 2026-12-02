import type { FieldState, InvoiceStatus, Severity, Verdict } from "../types";

/** Icon + word for every status, so nothing depends on colour alone. */

const SEVERITY_TONE: Record<Severity, string> = {
  blocker: "tone-block",
  warning: "tone-warn",
  info: "tone-info",
};

const SEVERITY_ICON: Record<Severity, string> = {
  blocker: "✕",
  warning: "!",
  info: "i",
};

const VERDICT_TONE: Record<Verdict, string> = {
  blocked: "tone-block",
  needs_review: "tone-warn",
  safe_to_approve: "tone-ok",
};

const VERDICT_LABEL: Record<Verdict, string> = {
  blocked: "Blocked",
  needs_review: "Needs review",
  safe_to_approve: "Safe to approve",
};

const FIELD_STATE: Record<FieldState, { tone: string; icon: string; label: string }> = {
  ok: { tone: "tone-ok", icon: "✓", label: "Checked" },
  review: { tone: "tone-warn", icon: "!", label: "Check this" },
  missing: { tone: "tone-info", icon: "–", label: "Not found" },
};

export function severityTone(severity: Severity): string {
  return SEVERITY_TONE[severity];
}

export function severityIcon(severity: Severity): string {
  return SEVERITY_ICON[severity];
}

export function VerdictChip({ verdict }: { verdict: Verdict }) {
  return (
    <span className={`chip ${VERDICT_TONE[verdict]}`}>
      {VERDICT_LABEL[verdict]}
    </span>
  );
}

export function FieldStateChip({ state }: { state: FieldState }) {
  const { tone, icon, label } = FIELD_STATE[state];
  return (
    <span className={`chip ${tone}`}>
      <span aria-hidden="true">{icon}</span>
      {label}
    </span>
  );
}

const STATUS_CHIP: Record<InvoiceStatus, { tone: string; label: string }> = {
  pending: { tone: "tone-info", label: "With the clerk" },
  awaiting_approval: { tone: "tone-warn", label: "Awaiting approval" },
  approved: { tone: "tone-ok", label: "Approved" },
  rejected: { tone: "tone-block", label: "Rejected" },
};

export function StatusChip({ status }: { status: InvoiceStatus }) {
  const { tone, label } = STATUS_CHIP[status];
  return <span className={`chip ${tone}`}>{label}</span>;
}
