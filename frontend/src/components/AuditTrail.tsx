import { formatTimestamp } from "../format";
import type { WorkflowEvent } from "../types";

const ACTION_WORDS: Record<WorkflowEvent["action"], string> = {
  correct: "corrected fields",
  submit: "submitted for approval",
  approve: "approved for payment",
  reject: "rejected",
  return: "returned to the clerk",
};

/** Who did what, in order.
 *
 *  A council has to answer "who approved this payment, and on what basis"
 *  long after everyone involved has forgotten, so this is a product feature
 *  rather than debug output.
 */
export default function AuditTrail({ events }: { events: WorkflowEvent[] }) {
  if (events.length === 0) {
    return (
      <p className="muted small">
        Nothing has happened to this invoice yet beyond being read.
      </p>
    );
  }

  return (
    <ol className="checks">
      {events.map((event, index) => (
        <li key={`${event.action}-${index}`} className="tone-info">
          <span className="checks__icon" aria-hidden="true">
            {index + 1}
          </span>
          <div>
            <strong>{event.actor}</strong>{" "}
            <span className="muted">({event.role === "admin" ? "approver" : "clerk"})</span>{" "}
            {ACTION_WORDS[event.action]}
            <div className="small" style={{ opacity: 0.8, marginTop: "0.15rem" }}>
              {formatTimestamp(event.at)}
            </div>
            {event.reason ? (
              <div className="small" style={{ marginTop: "0.25rem" }}>
                “{event.reason}”
              </div>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  );
}
