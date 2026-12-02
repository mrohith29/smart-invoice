# Questions & Assumptions

The brief says the council is a real customer with real constraints, and to
write down what I would ask them. These are the questions whose answers would
actually change what I built, roughly in order of how much damage a wrong
guess does. Against each one is the assumption I made in the meantime and
what I would have to change if the real answer differs.

> **Status:** two of these have now been answered — approval authority
> (question 4) and whether sample documents would be provided. The rest have
> not. Where a question is marked **blocking**, I think the design is not safe
> to put in front of a real clerk until it is answered.

---

## Assumption zero: which country's rules apply

Nothing in the brief names a country, a currency or a tax regime. The only
evidence is the word "council" — in British English the standard term for the
local authority that actually pays supplier invoices. India would say municipal
corporation; the US uses "city council" for a legislative body rather than an
accounts payable function. So I read the customer as a UK local authority and
built to that: sterling, day-first dates, HMRC VAT numbers, GDPR, WCAG 2.2 AA.

That is an inference from a single word, and it is the assumption I would most
like corrected, because it sits upstream of several of the questions below.

**What it would cost to be wrong is small and bounded.** The locale-specific
logic is one 57-line module (`app/domains/validation/vat.py`), one currency
check, three currency-symbol maps and the test fixtures. Everything that
carries the product idea — the arithmetic checks, duplicate detection, the
correction audit trail, the whole interface — is jurisdiction-neutral. For an
Indian authority it would be a GSTIN checksum in place of VAT modulus-97, TDS
in place of CIS deductions, and the DPDP Act 2023 in place of GDPR; day-first
dates happen to be correct either way.

I chose to follow the brief's own evidence rather than default to a locale I
know better. Being specific is deliberate: a tool that only checks that the
numbers add up shows less understanding of the customer than one that knows a
VAT number carries a check digit.

---

## 1. Can invoice data leave the UK, or be processed by a US model provider at all? **(blocking)**

This is the question that could invalidate the whole architecture, which is
why it is first. Invoices from sole traders routinely contain personal data —
a plumber's home address is both his business address and his home. Sending
that to Google's API is a processing operation that needs a lawful basis, a
data processing agreement, and almost certainly an entry in the council's
Record of Processing Activities.

**What I assumed:** that a cloud model is acceptable for a prototype, and that
nothing in this repository will be pointed at real supplier data until the
council says otherwise.

**What changes if I'm wrong:** quite a lot, but not everything. The extraction
step is deliberately isolated behind one class
(`app/domains/extraction/gemini.py`) with a single `extract()` method, so
swapping Gemini for a self-hosted model, or for an on-premise document service,
touches one file. Every check, the duplicate detection and the entire UI are
provider-agnostic and would survive the change unaltered.

**Related, and nearly as important:** how long may extracted data be kept, and
is there an existing DPIA for AP automation I should be working inside? That
matters more now than it did in my first version, because the tool keeps the
document as well as the fields — see question 9.

---

## 2. Is there a purchase order to match against?

Councils run three-way matching — purchase order, goods receipt, invoice — and
in practice that is how duplicate and fraudulent invoices are actually caught.
A tool that only reads the PDF is working with one leg of a three-legged stool.

**What I assumed:** no PO data is available to me, so duplicate detection works
only from invoice content and history.

**What changes if I'm wrong:** this is the single biggest accuracy improvement
available. If I can query open POs, then "does this invoice match an open PO,
and does that PO have enough remaining value to cover it" becomes a far
stronger signal than anything I can infer from the document alone. I extract
`purchase_order_number` already, in anticipation, but nothing consumes it yet.

> **Related, and answered:** I also asked for a sample invoice or purchase
> order to work from. None would be supplied — the instruction was to source or
> generate my own test set, make it varied (clean machine-readable PDFs, a scan
> or photo, a missing field, totals that don't add up, a near-duplicate pair),
> and submit it, because the choice of test cases is itself part of what is
> being assessed. So the fixtures are generated: reproducible from a seed, free
> of real supplier data, and able to carry planted faults that a collected set
> could not. The README maps all 17 against those five cases. It leaves the PO
> question above untouched, though — being told to generate my own documents
> says nothing about whether the council's PO data could be queried in
> production.

---

## 3. Which finance system does this feed, and in what format? Does it already de-duplicate?

**What I assumed:** that the output is read by a human who then keys it into
the payment system, so the deliverable is a screen rather than a file.

**What changes if I'm wrong:** if the target is Unit4, Civica or Oracle with a
defined import format, the real deliverable is an export in that format and the
screen becomes a review step before it. Worth knowing before building any
export. And if the finance system already blocks duplicate invoice numbers per
supplier, then my tier-2 check is redundant and tier 3 — the re-issue under a
new reference — is the only one earning its place.

---

## 4. Who may approve what, and at what value? **(partly answered)**

> **Asked:** could the clerk be the final authority who approves the request?
>
> **Answered:** no — keep the clerk and the approver separate. The clerk
> uploads, reviews the extracted data, corrects what needs correcting and
> submits; the final approve or reject action sits with an Admin/Approver
> role, because in a council finance context the person preparing an invoice
> should not be the person authorising payment on it. Two roles is enough.

That confirms the assumption below, which was already built before I asked —
including the part I was least sure of, that the approver must not be able to
edit the figures. **One thing I read differently:** the answer puts *reject*
with the approver alongside approve, and in this implementation either role can
reject while only the approver can approve. The reasoning is in the README's
two-roles section — briefly, segregation of duties exists to control money
leaving, a rejection moves no money, and so a clerk can stop an invoice but
never release one. It is one line of the transition table if the council wants
it the other way.

**What is still open** is value thresholds: whether approval changes above some
amount, and whether a clerk may ever approve their own work when the team is
short-staffed.

**What I assumed:** two roles, not one. A clerk reads and corrects the invoice
and submits it; an approver releases it for payment. I assumed no value
thresholds — every invoice takes the same one approval regardless of amount —
and I assumed segregation of duties is wanted, so the approver cannot edit the
figures and whoever corrected or submitted an invoice cannot approve it.

That last pair is an assumption with teeth, and it is the one I'd most want
confirmed. It is standard public-sector financial control, and the brief's own
story — an invoice paid twice — is exactly what one pair of eyes produces. But
it has a cost: a three-person accounts team on a Friday afternoon may find that
nobody is available to approve, and a control that blocks the work gets
defeated outside the tool. I would rather start strict and be asked to relax it
than the reverse, so the strict version is what is built, and the rule lives in
one table (`app/domains/workflow/transitions.py`) precisely so that relaxing it
is a one-line change rather than a redesign.

**What changes if I'm wrong:**

- *If there are value thresholds* — likely; most councils have a scheme of
  delegation — the transition table grows a condition on `total_amount` and a
  second approval state. The data model already carries the amount and the
  full event history, so this is additive.
- *If a clerk may approve their own work when short-staffed*, the maker-checker
  check becomes configurable rather than absolute, and the audit trail should
  then mark those invoices so an auditor can find them. Recording the
  exception is what makes it acceptable.
- *If approvers are expected to correct figures themselves*, I would push back
  once: that removes the check rather than speeding it up. If the council still
  wanted it, the honest implementation is to let the approver edit *and* log it
  as a correction attributed to them, so the trail shows that the figures and
  the approval came from the same person.

**What this still isn't:** authentication. The role is asserted by the browser
in a header and the server believes it, so the trail records a claimed name,
not a proven one. Single sign-on in front of the app is the fix, and it touches
one function (`get_actor()`). Until then, nothing here should hold real
supplier data.

Connected: can "safe to approve" ever mean *automatically* approved, or must a
human always press the button? I assumed the latter throughout. The tool never
pays anything and never auto-approves.

---

## 5. What should happen to a rejected invoice?

**What I assumed:** rejection is a status change with a mandatory written
reason, and a human picks it up from there. Rejection is terminal — there is no
un-reject. If an invoice was rejected in error, the correct move is to upload
it again, which the duplicate detection will then flag against the rejected
original, so the second look is deliberate rather than accidental.

I also assumed rejection and *return to the clerk* are different acts and both
are needed. "Return" means the invoice is wrong and fixable in-house; "reject"
means the council is not paying it. Collapsing them would force an approver to
reject an invoice over a mistyped date, which hides real rejections in noise.

**What changes if I'm wrong:** if the clerk is expected to email the supplier,
that is a workflow with templates and a record of what was sent. If rejections
need to be reversible, the transition table gains a `reopen` action limited to
an approver — cheap to add, but it should not be added without knowing who is
allowed to use it.

---

## 6. Which edge cases are routine rather than exotic?

Specifically: **VAT reverse charge** on construction, **CIS deductions**,
self-billing arrangements, consolidated statements sent instead of invoices,
and credit notes.

**What I assumed:** credit notes are common enough to handle explicitly (they
are detected and blocked from payment). Reverse charge and CIS are not handled
at all.

**What changes if I'm wrong:** a CIS invoice has a deduction line that makes
the arithmetic check fire incorrectly — the gross and net differ by the
deduction — so a council with significant construction spend would see false
blockers until that is modelled. This is the most likely source of day-one
false positives.

---

## 7. What volume, and how fast?

**What I assumed:** "hundreds a week" means a few hundred, arriving unevenly,
with no hard latency requirement beyond a clerk not staring at a blank screen.
A single container is ample.

**What changes if I'm wrong:** batch upload of a morning's post is a different
product from one-at-a-time, and duplicate detection currently scans the whole
history in memory, which is fine for a few thousand invoices and is not fine
for a few hundred thousand.

---

## 8. Is WCAG 2.2 AA required, and what assistive technology is in use?

Public sector bodies have a legal accessibility duty, so I assume yes.

**What I assumed:** I built to the basics — real labels on every field,
keyboard operable throughout, status never communicated by colour alone (every
chip and banner carries an icon and a word), live regions so a changed verdict
is announced. I have **not** tested with a screen reader or run an audit, so I
cannot claim conformance.

---

## 9. How long may we keep the invoice itself, and who may look at it? **(blocking before real data)**

This question only exists because of a decision I changed. The first version
of the tool stored nothing but the extracted fields and a SHA-256 of the file,
on data-minimisation grounds — less personal data retained, smaller problem.
I reversed it: the uploaded document is now kept and shown every time the
record is opened.

**Why I reversed it.** The product is approval, not extraction. An approver is
releasing public money against a number someone else typed, and the control
only means anything if they can see the paper that number came from. An
auditor's first question is "show me the original invoice". A tool that throws
the document away makes the approver trust the extraction, which is the exact
dependency the whole design is meant to remove. Minimising data by deleting
the evidence was optimising the wrong thing.

**What that leaves unanswered**, and it is the council's to answer, not mine:

- **How long?** Invoices support the accounts, so there is a statutory
  retention period (HMRC expects VAT records kept for six years), but a
  *rejected* invoice from a supplier who was never paid may not need keeping
  at all. Right now nothing is ever deleted. That is the gap I am least
  comfortable with.
- **Who may read it?** Any caller can fetch any stored document today. With
  real sign-on that becomes a question about whether every clerk may open
  every invoice, or only their own queue.
- **Does it have to stay in the UK?** A document store makes question 1 above
  sharper, not softer: it is now a durable copy of personal data, not a
  transient one.

**What changes if I'm wrong about keeping it:** `put_document` /
`get_document` on the repository are the only two places that touch the bytes,
so "keep nothing" is a config flag away, and a retention job is a scheduled
delete over `documents.files` by upload date. Neither is hard. Deciding the
policy is the part I should not do on a council's behalf.

---

## Smaller assumptions, recorded for completeness

| Assumption | Why | Risk if wrong |
| --- | --- | --- |
| Dates are day-first (UK) | A UK council; `03/04/2025` is 3 April | An ambiguous numeric date is flagged as a note rather than guessed silently |
| Payment is in sterling | Council pays in GBP | Foreign currency is flagged for a human, never converted |
| Standard VAT is 20% | Current UK rate | Only used for display; no check depends on the rate |
| One invoice per file | Simplest reading of the brief | A multi-invoice sheet is read as one invoice and the rest silently lost; fixture 16 exists to prove this limit is real |
| One file per upload — no batch or multi-select | The job is assumed to be done one scan at a time, which is the simplest thing that proves the idea | If a morning's post is cleared in one sitting this is the costliest assumption to have got wrong: batch needs a queue, per-file progress and a fast path for the clean ones, so it changes the interface rather than extending it |
| Line items need not be editable | A clerk can fix the totals that drive payment | A wrong breakdown with a right total passes |
| Roles are asserted, not authenticated | The workflow is the interesting part; identity is a sign-on layer in front of it | Anyone can claim any role, so the audit trail records a claimed name rather than a proven one — not safe for real data |
| A returned invoice goes back to the clerk who had it, not to a shared pool | Small team, invoice already in someone's hands | With a larger team a returned invoice could sit unnoticed; it needs a queue and an owner |
| Uploaded documents are kept (GridFS), with no retention limit | An approver and an auditor both need to see the original, not just the figures typed off it | The council holds personal data indefinitely with no deletion policy — question 9 above, and the one thing here I would not ship without an answer |
