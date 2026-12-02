import type { Check } from "../types";
import { severityIcon, severityTone } from "./StatusBits";

const SEVERITY_WORD: Record<Check["severity"], string> = {
  blocker: "Blocker",
  warning: "Warning",
  info: "Note",
};

/** Every check, strongest first. The stable code is shown so a verification
 *  log can refer to a specific check rather than paraphrasing it. */
export default function ChecksList({ checks }: { checks: Check[] }) {
  if (checks.length === 0) {
    return (
      <p className="muted small">
        No issues found. All arithmetic, date, VAT and duplicate checks passed.
      </p>
    );
  }

  return (
    <ul className="checks">
      {checks.map((check, index) => (
        <li
          key={`${check.code}-${index}`}
          className={severityTone(check.severity)}
        >
          <span className="checks__icon" aria-hidden="true">
            {severityIcon(check.severity)}
          </span>
          <div>
            <strong>{SEVERITY_WORD[check.severity]}:</strong> {check.message}
            <div className="small" style={{ opacity: 0.75, marginTop: "0.2rem" }}>
              <code>{check.code}</code>
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}
