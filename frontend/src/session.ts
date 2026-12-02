/** Who the browser is acting as.
 *
 *  This is a role *selector*, not a login: the backend trusts the headers it
 *  is sent. It exists so the two-role workflow can be built and demonstrated,
 *  and the UI says so plainly rather than implying security it does not have.
 *  Real deployment puts the council's single sign-on in front of this and
 *  nothing else changes.
 *
 *  The two names are fixed. A free-text name would let one person sign the
 *  audit trail as anybody, which is worse than an obvious demo: the trail
 *  would look like evidence without being any. Fixed names also make the
 *  maker-checker rule demonstrable -- Sam cannot approve what Sam submitted.
 */

export type Role = "clerk" | "admin";

export interface Session {
  role: Role;
  name: string;
}

/** The only two actors in the demo. */
export const NAMES: Record<Role, string> = {
  clerk: "Sam Clerk",
  admin: "Dana Approver",
};

const STORAGE_KEY = "smart-invoice.role";

const DEFAULT_ROLE: Role = "clerk";

function sessionFor(role: Role): Session {
  return { role, name: NAMES[role] };
}

function load(): Session {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "clerk" || stored === "admin") return sessionFor(stored);
  } catch {
    // Private windows and blocked site data both throw here.
  }
  return sessionFor(DEFAULT_ROLE);
}

let current: Session = load();

export function getSession(): Session {
  return current;
}

export function setSession(next: Session): void {
  // The name always follows the role; it is never the caller's to choose.
  current = sessionFor(next.role);
  try {
    localStorage.setItem(STORAGE_KEY, current.role);
  } catch {
    // Remembering the selection is a convenience, not a requirement.
  }
}

/** Headers identifying the actor, attached to every request. */
export function actorHeaders(): Record<string, string> {
  return { "X-Role": current.role, "X-Actor": current.name };
}
