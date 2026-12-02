import { useId } from "react";

import { NAMES, type Session } from "../session";

interface Props {
  session: Session;
  onChange: (next: Session) => void;
  disabled: boolean;
}

/** Role selector, labelled as the demo aid it is.
 *
 *  Deliberately not dressed up as a login, and the names are fixed rather than
 *  typed: an audit trail you can sign with any name you like is worse than one
 *  that is plainly a demo, because it looks like evidence. Two fixed people
 *  keep the maker-checker rule honest and demonstrable.
 */
export default function RoleSwitcher({ session, onChange, disabled }: Props) {
  const groupId = useId();

  return (
    <fieldset
      style={{
        border: 0,
        padding: 0,
        margin: 0,
        display: "flex",
        gap: "0.5rem",
        alignItems: "center",
        flexWrap: "wrap",
      }}
    >
      <legend className="visually-hidden">Acting as</legend>

      <div
        role="radiogroup"
        aria-labelledby={groupId}
        style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}
      >
        <span id={groupId} className="small muted">
          Acting as
        </span>
        {(["clerk", "admin"] as const).map((role) => (
          <label
            key={role}
            className={`chip ${session.role === role ? "tone-ok" : "tone-info"}`}
            style={{ cursor: disabled ? "not-allowed" : "pointer" }}
          >
            <input
              type="radio"
              name="role"
              value={role}
              checked={session.role === role}
              disabled={disabled}
              onChange={() => onChange({ role, name: NAMES[role] })}
              style={{ marginRight: "0.3rem" }}
            />
            {NAMES[role]}
            <span className="muted" style={{ marginLeft: "0.3rem" }}>
              ({role === "clerk" ? "clerk" : "approver"})
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
