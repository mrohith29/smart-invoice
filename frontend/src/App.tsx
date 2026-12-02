import { useCallback, useEffect, useMemo, useState } from "react";

import { api } from "./api";
import AuditTrail from "./components/AuditTrail";
import ChecksList from "./components/ChecksList";
import DocumentPreview from "./components/DocumentPreview";
import DuplicateNotice from "./components/DuplicateNotice";
import FieldGrid, { FIELD_DEFS } from "./components/FieldGrid";
import HistoryPanel from "./components/HistoryPanel";
import LineItemsTable from "./components/LineItemsTable";
import RoleSwitcher from "./components/RoleSwitcher";
import { StatusChip } from "./components/StatusBits";
import UploadZone from "./components/UploadZone";
import VerdictBanner from "./components/VerdictBanner";
import { formatTimestamp, toInputValue } from "./format";
import { getSession, setSession as persistSession, type Session } from "./session";
import type {
  EditableField,
  ExtractedInvoice,
  InvoiceRecord,
  InvoiceStatus,
  InvoiceSummary,
  Role,
} from "./types";

const NUMERIC_FIELDS = new Set(
  FIELD_DEFS.filter((def) => def.numeric).map((def) => def.name),
);

/** Actions that need a written reason before they are allowed. */
type ReasonedAction = "reject" | "return";

interface Queue {
  label: string;
  status: InvoiceStatus | undefined;
  empty: string;
}

/** The sidebar queues each role gets, in the order they matter to them.
 *
 *  A clerk's first queue is their own unfinished work. An invoice that was
 *  read and corrected but never submitted is invisible to the approver and
 *  easy to forget, which is exactly how an invoice sits unpaid for a month
 *  and the supplier re-issues it -- the duplicate this tool exists to catch.
 */
const QUEUES: Record<Role, Queue[]> = {
  clerk: [
    {
      label: "Waiting for you",
      status: "pending",
      empty: "Nothing waiting. Every invoice you have read has been sent on.",
    },
    {
      label: "Sent for approval",
      status: "awaiting_approval",
      empty: "Nothing with an approver at the moment.",
    },
    {
      label: "All invoices",
      status: undefined,
      empty:
        "Nothing processed yet. Each invoice you upload is checked against this list for duplicates.",
    },
  ],
  admin: [
    {
      label: "Awaiting approval",
      status: "awaiting_approval",
      empty: "Nothing to approve. The clerks have not submitted anything yet.",
    },
    {
      label: "All invoices",
      status: undefined,
      empty: "No invoices have been processed yet.",
    },
  ],
};

function defaultQueue(role: Role): InvoiceStatus | undefined {
  return QUEUES[role][0].status;
}

function draftFrom(extracted: ExtractedInvoice): Record<string, string> {
  const draft: Record<string, string> = {};
  for (const def of FIELD_DEFS) {
    draft[def.name] = toInputValue(extracted[def.name]);
  }
  return draft;
}

/** Diff the draft against what the model produced, converting numeric fields.
 *  Returns the changed fields only, so the audit trail stays meaningful. */
function changedFields(
  draft: Record<string, string>,
  extracted: ExtractedInvoice,
):
  | { ok: true; fields: Record<string, string | number | null> }
  | { ok: false; message: string } {
  const fields: Record<string, string | number | null> = {};

  for (const def of FIELD_DEFS) {
    const raw = (draft[def.name] ?? "").trim();
    const current = extracted[def.name];
    let value: string | number | null;

    if (NUMERIC_FIELDS.has(def.name)) {
      if (raw === "") {
        value = null;
      } else {
        // Tolerate what a clerk actually types: "£1,234.56".
        const cleaned = raw.replace(/[\s,£€$]/g, "");
        const parsed = Number(cleaned);
        if (!Number.isFinite(parsed)) {
          return {
            ok: false,
            message: `“${raw}” is not a number. Fix ${def.label} before saving.`,
          };
        }
        value = parsed;
      }
    } else {
      value = raw === "" ? null : raw;
    }

    const unchanged =
      value === current ||
      (value === null && (current === null || current === undefined));
    if (!unchanged) fields[def.name] = value;
  }

  return { ok: true, fields };
}

export default function App() {
  const [session, setSessionState] = useState<Session>(getSession);
  const [record, setRecord] = useState<InvoiceRecord | null>(null);
  const [history, setHistory] = useState<InvoiceSummary[]>([]);
  const [queue, setQueue] = useState<InvoiceStatus | undefined>(() =>
    defaultQueue(getSession().role),
  );
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [justification, setJustification] = useState("");
  const [pendingAction, setPendingAction] = useState<ReasonedAction | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isClerk = session.role === "clerk";

  const refreshHistory = useCallback(async (status?: InvoiceStatus) => {
    try {
      setHistory(await api.list(status));
    } catch (cause) {
      // A failed history fetch must not hide a successful extraction.
      console.error("Could not load history", cause);
    }
  }, []);

  useEffect(() => {
    void refreshHistory(queue);
  }, [refreshHistory, queue]);

  const applyRecord = useCallback((next: InvoiceRecord) => {
    setRecord(next);
    setDraft(draftFrom(next.extracted));
    setJustification("");
    setPendingAction(null);
    setReason("");
  }, []);

  function changeSession(next: Session) {
    persistSession(next);
    setSessionState(next);
    setError(null);
    setPendingAction(null);
    // Each role lands on its own first queue: the approver on what is waiting
    // for a decision, the clerk on what is still waiting on them.
    setQueue(defaultQueue(next.role));
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  const handleUpload = (file: File) =>
    run(async () => {
      applyRecord(await api.upload(file));
      await refreshHistory(queue);
    });

  const handleOpen = (id: string) =>
    run(async () => {
      applyRecord(await api.get(id));
    });

  const handleSave = () =>
    run(async () => {
      if (!record) return;
      const diff = changedFields(draft, record.extracted);
      if (!diff.ok) {
        setError(diff.message);
        return;
      }
      if (Object.keys(diff.fields).length === 0) {
        setError("Nothing has been changed.");
        return;
      }
      applyRecord(await api.correct(record.id, diff.fields));
      await refreshHistory(queue);
    });

  const handleSubmit = () =>
    run(async () => {
      if (!record) return;
      applyRecord(await api.submit(record.id, justification || undefined));
      await refreshHistory(queue);
    });

  const handleApprove = () =>
    run(async () => {
      if (!record) return;
      applyRecord(await api.approve(record.id, justification || undefined));
      await refreshHistory(queue);
    });

  const handleReasonedAction = () =>
    run(async () => {
      if (!record || !pendingAction) return;
      const next =
        pendingAction === "reject"
          ? await api.reject(record.id, reason)
          : await api.returnToClerk(record.id, reason);
      applyRecord(next);
      await refreshHistory(queue);
    });

  const hasEdits = useMemo(() => {
    if (!record) return false;
    const diff = changedFields(draft, record.extracted);
    return diff.ok && Object.keys(diff.fields).length > 0;
  }, [draft, record]);

  const activeQueue =
    QUEUES[session.role].find((option) => option.status === queue) ??
    QUEUES[session.role][0];

  const blocked = record?.validation.verdict === "blocked";
  const canEdit = Boolean(record && isClerk && record.status === "pending");
  const canDecide = Boolean(
    record && !isClerk && record.status === "awaiting_approval",
  );
  const needsJustification = Boolean(blocked && (canEdit || canDecide));

  return (
    <>
      <header className="masthead">
        <div className="masthead__inner">
          <h1>Smart Invoice</h1>
          <p>
            Reads a supplier invoice and shows what is safe to approve — and
            what a person needs to look at.
          </p>
          <div style={{ marginLeft: "auto", alignSelf: "center" }}>
            <RoleSwitcher
              session={session}
              onChange={changeSession}
              disabled={busy}
            />
          </div>
        </div>
      </header>

      <div className="shell">
        <main>
          <div role="alert" aria-live="assertive">
            {error ? (
              <div className="banner tone-block">
                <span className="banner__icon" aria-hidden="true">
                  ✕
                </span>
                <div>
                  <h2>Something went wrong</h2>
                  <p>{error}</p>
                </div>
              </div>
            ) : null}
          </div>

          {!record ? (
            isClerk ? (
              <UploadZone onFile={handleUpload} busy={busy} />
            ) : (
              <div className="banner tone-info">
                <span className="banner__icon" aria-hidden="true">
                  i
                </span>
                <div>
                  <h2>Nothing selected</h2>
                  <p>
                    Choose an invoice from the approval queue. Approvers review
                    what clerks submit — uploading and editing are the clerk's
                    job, so that the person who checks the figures is never the
                    person who approves them.
                  </p>
                </div>
              </div>
            )
          ) : (
            <>
              <div
                className="actions"
                style={{ marginBottom: "1rem", justifyContent: "space-between" }}
              >
                <div>
                  <strong>{record.filename}</strong>{" "}
                  <StatusChip status={record.status} />
                  <div className="muted small">
                    Read {formatTimestamp(record.created_at)}
                    {record.submitted_by
                      ? ` · submitted by ${record.submitted_by}`
                      : ""}
                    {record.approved_by ? ` · approved by ${record.approved_by}` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setRecord(null);
                    setError(null);
                  }}
                >
                  {isClerk ? "Upload another" : "Back to the queue"}
                </button>
              </div>

              <VerdictBanner
                verdict={record.validation.verdict}
                checks={record.validation.checks}
              />
              <DuplicateNotice
                duplicates={record.duplicates}
                onOpen={handleOpen}
              />

              <div className="split">
                <section className="card" aria-labelledby="preview-heading">
                  <h2 className="card__title" id="preview-heading">
                    The document
                  </h2>
                  <DocumentPreview
                    invoiceId={record.id}
                    filename={record.filename}
                    contentType={record.content_type}
                  />
                </section>

                <section className="card" aria-labelledby="fields-heading">
                  <h2 className="card__title" id="fields-heading">
                    Extracted fields
                  </h2>
                  <FieldGrid
                    draft={draft}
                    fieldStates={record.validation.field_states}
                    confidences={record.extracted.field_confidences}
                    disabled={busy || !canEdit}
                    onChange={(field: EditableField, value: string) =>
                      setDraft((prev) => ({ ...prev, [field]: value }))
                    }
                  />

                  {!isClerk && record.status === "awaiting_approval" ? (
                    <p className="muted small" style={{ marginTop: "0.75rem" }}>
                      Read-only. If a figure is wrong, return the invoice to the
                      clerk rather than changing it here — an approver who can
                      edit the amount is not a check on it.
                    </p>
                  ) : null}

                  {needsJustification && !pendingAction ? (
                    <div style={{ marginTop: "1rem" }}>
                      <label
                        className="field__label"
                        htmlFor="justification"
                        style={{ display: "block", marginBottom: "0.25rem" }}
                      >
                        {canDecide
                          ? "Reason for approving a blocked invoice"
                          : "Note explaining why this blocked invoice should still go for approval"}
                      </label>
                      <textarea
                        id="justification"
                        rows={2}
                        value={justification}
                        disabled={busy}
                        onChange={(event) => setJustification(event.target.value)}
                        placeholder="e.g. Confirmed with the supplier that the earlier invoice was cancelled."
                      />
                      <p className="muted small">
                        Kept with the invoice as a record of who decided what.
                      </p>
                    </div>
                  ) : null}

                  {pendingAction ? (
                    <div style={{ marginTop: "1rem" }}>
                      <label
                        className="field__label"
                        htmlFor="reason"
                        style={{ display: "block", marginBottom: "0.25rem" }}
                      >
                        {pendingAction === "reject"
                          ? "Why are you rejecting this invoice?"
                          : "Why are you returning this to the clerk?"}
                      </label>
                      <textarea
                        id="reason"
                        rows={2}
                        value={reason}
                        disabled={busy}
                        autoFocus
                        onChange={(event) => setReason(event.target.value)}
                        placeholder={
                          pendingAction === "reject"
                            ? "e.g. The service was never delivered."
                            : "e.g. The PO number does not match our order."
                        }
                      />
                      <div className="actions" style={{ marginTop: "0.6rem" }}>
                        <button
                          type="button"
                          className="primary"
                          onClick={handleReasonedAction}
                          disabled={busy || reason.trim() === ""}
                        >
                          Confirm{" "}
                          {pendingAction === "reject" ? "rejection" : "return"}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setPendingAction(null);
                            setReason("");
                          }}
                          disabled={busy}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="actions" style={{ marginTop: "1rem" }}>
                      {canEdit ? (
                        <>
                          <button
                            type="button"
                            onClick={handleSave}
                            disabled={busy || !hasEdits}
                          >
                            Save corrections
                          </button>
                          <button
                            type="button"
                            className="primary"
                            onClick={handleSubmit}
                            disabled={
                              busy ||
                              hasEdits ||
                              (blocked && justification.trim() === "")
                            }
                          >
                            Submit for approval
                          </button>
                        </>
                      ) : null}

                      {canDecide ? (
                        <>
                          <button
                            type="button"
                            className="primary"
                            onClick={handleApprove}
                            disabled={
                              busy || (blocked && justification.trim() === "")
                            }
                          >
                            Approve for payment
                          </button>
                          <button
                            type="button"
                            onClick={() => setPendingAction("return")}
                            disabled={busy}
                          >
                            Return to clerk
                          </button>
                        </>
                      ) : null}

                      {canEdit || canDecide ? (
                        <button
                          type="button"
                          className="danger"
                          onClick={() => setPendingAction("reject")}
                          disabled={busy}
                        >
                          Reject
                        </button>
                      ) : null}
                    </div>
                  )}

                  {hasEdits && canEdit ? (
                    <p className="muted small" style={{ marginTop: "0.5rem" }}>
                      Save your corrections before submitting — the checks are
                      re-run against the corrected figures.
                    </p>
                  ) : null}

                  {record.status === "awaiting_approval" && isClerk ? (
                    <p className="muted small" style={{ marginTop: "0.5rem" }}>
                      Submitted and waiting for an approver. It cannot be edited
                      until an approver returns it.
                    </p>
                  ) : null}

                  {record.status === "approved" || record.status === "rejected" ? (
                    <p className="muted small" style={{ marginTop: "0.5rem" }}>
                      This invoice has been {record.status} and can no longer be
                      changed.
                      {record.override_reason
                        ? ` Reason given: “${record.override_reason}”`
                        : ""}
                    </p>
                  ) : null}
                </section>
              </div>

              <section className="card" aria-labelledby="checks-heading">
                <h2 className="card__title" id="checks-heading">
                  What was checked
                </h2>
                <ChecksList checks={record.validation.checks} />
              </section>

              <section className="card" aria-labelledby="lines-heading">
                <h2 className="card__title" id="lines-heading">
                  Line items
                </h2>
                <LineItemsTable
                  items={record.extracted.line_items}
                  currency={record.extracted.currency}
                />
              </section>

              {record.extracted.extraction_notes ? (
                <section className="card" aria-labelledby="notes-heading">
                  <h2 className="card__title" id="notes-heading">
                    Notes from the reader
                  </h2>
                  <p className="small">{record.extracted.extraction_notes}</p>
                </section>
              ) : null}

              <section className="card" aria-labelledby="trail-heading">
                <h2 className="card__title" id="trail-heading">
                  Audit trail
                </h2>
                <AuditTrail events={record.events} />
              </section>

              {record.corrections.length > 0 ? (
                <section className="card" aria-labelledby="corrections-heading">
                  <h2 className="card__title" id="corrections-heading">
                    Corrections made ({record.corrections.length})
                  </h2>
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Field</th>
                        <th scope="col">Was read as</th>
                        <th scope="col">Corrected to</th>
                        <th scope="col">By</th>
                        <th scope="col">When</th>
                      </tr>
                    </thead>
                    <tbody>
                      {record.corrections.map((correction, index) => (
                        <tr key={`${correction.field}-${index}`}>
                          <td>{correction.field}</td>
                          <td>{toInputValue(correction.previous) || "—"}</td>
                          <td>{toInputValue(correction.new) || "—"}</td>
                          <td>{correction.by ?? "—"}</td>
                          <td>{formatTimestamp(correction.at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              ) : null}

              <section className="card" aria-labelledby="meta-heading">
                <h2 className="card__title" id="meta-heading">
                  How this was read
                </h2>
                <p className="small muted">
                  Model {record.extraction.provider_model} · took{" "}
                  {(record.extraction.latency_ms / 1000).toFixed(1)}s ·{" "}
                  {record.extraction.input_tokens ?? "?"} tokens in,{" "}
                  {record.extraction.output_tokens ?? "?"} out · document
                  fingerprint {record.file_sha256.slice(0, 12)}…
                  {record.extraction.attempts > 1
                    ? ` · took ${record.extraction.attempts} attempts (the model provider was busy)`
                    : ""}
                </p>
              </section>
            </>
          )}
        </main>

        <aside>
          <div className="actions" style={{ marginBottom: "0.75rem" }}>
            {QUEUES[session.role].map((option) => (
              <button
                key={option.label}
                type="button"
                onClick={() => setQueue(option.status)}
                aria-pressed={queue === option.status}
                style={
                  queue === option.status
                    ? { borderColor: "var(--accent)", borderWidth: 2 }
                    : undefined
                }
              >
                {option.label}
              </button>
            ))}
          </div>
          <HistoryPanel
            title={activeQueue.label}
            emptyMessage={activeQueue.empty}
            items={history}
            activeId={record?.id ?? null}
            onSelect={handleOpen}
          />
        </aside>
      </div>
    </>
  );
}
