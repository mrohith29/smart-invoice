import type { Check, Verdict } from "../types";

interface Props {
  verdict: Verdict;
  checks: Check[];
}

/** The one thing a clerk should read first. Announced to screen readers when
 *  it changes, because correcting a field can flip the verdict. */
export default function VerdictBanner({ verdict, checks }: Props) {
  const blockers = checks.filter((c) => c.severity === "blocker").length;
  const warnings = checks.filter((c) => c.severity === "warning").length;

  const content = {
    blocked: {
      tone: "tone-block",
      icon: "✕",
      heading: "Do not pay this yet",
      detail: `${blockers} ${blockers === 1 ? "issue" : "issues"} must be resolved by a person before this invoice can go to payment.`,
    },
    needs_review: {
      tone: "tone-warn",
      icon: "!",
      heading: "Needs a human look",
      detail: `${warnings} ${warnings === 1 ? "thing" : "things"} did not look right. Check the flagged fields against the document.`,
    },
    safe_to_approve: {
      tone: "tone-ok",
      icon: "✓",
      heading: "Safe to approve",
      detail:
        "Every automatic check passed: the figures add up, the dates are sane and this invoice has not been seen before.",
    },
  }[verdict];

  return (
    <div className={`banner ${content.tone}`} role="status" aria-live="polite">
      <span className="banner__icon" aria-hidden="true">
        {content.icon}
      </span>
      <div>
        <h2>{content.heading}</h2>
        <p>{content.detail}</p>
      </div>
    </div>
  );
}
