# The Invoice That Almost Got Paid: Mariyala Rohith

Upload a supplier invoice, see the fields read from it, and — the part that
matters — see which are safe to act on and which need a person to look at the
paper.

> **Live:** **https://smart-invoice-lq6z.onrender.com/** — free Render
> instance, so if it has been idle a while the first request takes about a
> minute to wake. That is the free tier, not a hung app.
>
> **Walkthrough:**
> [5-minute video](https://drive.google.com/file/d/1ufOX4Obcxywi4cYPZHT3OmBi9sshaAw1/view?usp=sharing)

| Section | What it covers |
| --- | --- |
| [The problem, in my words](#the-problem-in-my-words) | Why this is a trust problem rather than an extraction one |
| [Questions I asked (and the answers)](#questions-i-asked-and-the-answers-and-questions-id-still-ask) | The two that were answered, and the five I'd need to take this further |
| [Assumptions I made](#assumptions-i-made) | Why a UK council, and the two assumptions that carry risk |
| [What I built and how to run it](#what-i-built-and-how-to-run-it) | The trust layer, duplicate tiers, and the clerk/approver split |
| &nbsp;&nbsp;↳ [Running it](#running-it) | One Docker command, or the local dev setup |
| &nbsp;&nbsp;↳ [Deploying](#deploying) | The Render blueprint |
| [How I checked it works](#how-i-checked-it-works) | 113 tests, the 17 fixtures, the measured model choice, and what is still unverified |
| [How I used AI tools](#how-i-used-ai-tools) | The division of labour, and what I refused to delegate |
| [What I'd do next with more time](#what-id-do-next-with-more-time) | In the order I would actually do it |
| [Demo](#demo) | The walkthrough video |

---

## The problem, in my words

**What is actually going wrong.** A council's accounts team receives hundreds
of supplier invoices a week as PDFs and scans, and someone types each one into
the payment system by hand. Type thousands of numbers a week and some of them
come out wrong. Last month the same invoice got paid twice.

So the obvious job is to read the invoice automatically and save the typing.
That only solves half the problem. If a tool reads an invoice and quietly gets
one number wrong, the clerk has no way of knowing which one — so either they
check everything by hand anyway, which is the work I was supposed to remove, or
they trust it and a wrong payment goes out. A wrong number that looks right is
more dangerous than a blank one, because nobody looks twice at something that
looks fine.

**What I wanted it to feel like.** A clerk opens an invoice and knows within a
few seconds, without reading the small print, whether it is safe to pay. If
something is off, they are told what and where in plain words, with the
original document on screen to compare against. They are never asked to take
the computer's word for it.

**How I got there.** An AI model does the reading, which is the easy part now.
Everything built on top of it is about trust:

- It redoes the invoice's own arithmetic, checks the dates make sense, and
  checks the VAT number is a real one. These are things it can prove, so they
  decide the answer — not how confident the AI claims to be.
- It remembers every invoice it has seen and warns when a new one looks like
  one already dealt with, including the sneaky version: the same bill sent
  again under a different reference number. That is the one that gets paid
  twice.
- It ends on one of three answers — **safe to approve**, **needs review**, or
  **blocked** — and then two people are involved, not one. The clerk fixes
  anything misread and submits; someone else approves the payment. The person
  checking the numbers is never the person releasing the money.

---

## Questions I asked (and the answers), and questions I'd still ask

**Answered.** *Who approves after the clerk?* — keep clerk and approver
separate; approve belongs to the approver; two roles is enough. That is what is
built, and it was built before I asked. *Can I have sample invoices?* — no:
generate my own, varied, and submit it, because the choice of test cases is
itself assessed. The 17 fixtures are mapped to the cases asked for, below.

**Still open.** These are the ones I would need answered to take this MVP
further — each would change what I build next, not just how I build it. Every
one has an assumption standing in for it today, listed in the next section.

1. **Which fields actually get keyed into the payment system?** I read eleven.
   If five of them matter, the rest is clutter on screen and time spent
   checking things nobody uses.
2. **How does an invoice reach the clerk today** — shared mailbox, scanner,
   paper post? If they arrive in a mailbox, the tool should probably collect
   them itself rather than wait for someone to save each attachment and upload
   it by hand.
3. **What happens after approval — does the MVP hand anything off, or is
   "approved" the end of its job?** Today it ends there. An export or a
   write into the finance system is small work, but only once the format and
   whether that system de-duplicates already are known.
4. **Are two people reliably available?** Maker-checker is absolute in the
   build: the person who corrects an invoice cannot approve it. On a
   short-staffed Friday that could stall payments, and I would want to know
   whether a recorded exception is acceptable before relaxing it.
5. **Is uploading several files at once allowed, or expected?** I assumed the
   job is done one file per scan and built the review screen around a single
   invoice. Batch is not just more of the same screen — it needs a queue,
   per-file progress, and a way to clear the clean ones quickly without losing
   the "stop and look at this one" moment that the whole tool exists for. That
   is a different interface, so it is worth knowing before rather than after.

---

## Assumptions I made

**Why a UK council?** Nothing names a country; the only evidence is "council",
which in British English is the body that pays supplier invoices (India would
say municipal corporation, a US city council is a legislature). The
locale-specific part is one VAT module, one currency check and the fixtures,
while the arithmetic, duplicates and UI are jurisdiction-neutral — another
regime means swapping a checksum.

Also: sterling, dates day-first, one invoice per sheet, a cloud model
acceptable for a prototype but no real supplier data, and a human always
presses the button. Four that deserve naming:

- **Everything is built with Europe in view.** The customer is read as a UK
  local authority, so the defaults are European throughout: sterling, dates
  read day-first, VAT numbers checked the way HMRC checks them, and a euro
  invoice flagged for a person rather than quietly converted. The deployment
  blueprint pins the Frankfurt region for the same reason — the data sits
  where the council answers for it, under UK and EU data-protection rules.
  The honest exception is the extraction call, which goes to a US model
  provider: fine for a prototype, and the first thing that would have to
  change before real supplier data went near it.
- **One file at a time.** I assumed the job is completed one file per scan, so
  there is no multi-select and no batch queue. It keeps the review screen
  honest — one document, one set of figures, one decision — and it is the
  simplest thing that proves the idea. If the team clears a morning's post in
  one sitting, this is the assumption that costs the most to have got wrong,
  because batch changes the interface rather than extending it.
- **Roles are asserted, not authenticated.** The browser claims a role and the
  server believes it. The workflow, rules and audit trail are real and tested;
  the identity is not. SSO goes in front and changes `get_actor()` only.
- **The uploaded document is kept** (GridFS, with the fields and a SHA-256). I
  reversed this mid-build — the first version stored only fields and a hash, on
  data-minimisation grounds — because the product is approval, and an approver
  releasing public money needs the paper the figure came from. The cost: no
  retention policy, no access control on that endpoint. The gap I like least.

---

## What I built and how to run it

FastAPI + Pydantic, React + TypeScript (Vite), Gemini for extraction, MongoDB
for the ledger and GridFS for documents. One process serves the API and the
built UI, so there is one service and one URL. `app/domains/` holds extraction,
validation, duplicates, workflow and storage; `app/schemas/` holds the Pydantic
models, which double as Gemini's response schema.

**The trust layer.** The model is told *not* to do arithmetic: it transcribes
what is printed even when wrong, because an invoice that doesn't add up is the
signal and a model that "corrects" a subtotal destroys it. The deterministic
checks then compare the line items to the subtotal and each line's
`quantity × unit price` to its printed amount, `subtotal + VAT` to the total in
`Decimal`, parse dates day-first and say which reading an ambiguous
`03/04/2025` took, verify UK VAT numbers against HMRC's modulus-97 algorithm
(an overseas number reads "cannot verify", not "failed"), flag VAT charged with
no VAT number, and block credit notes and non-invoices from payment.

**Duplicates**, three tiers because they arrive in three shapes:

| Tier | Catches | Verdict |
| --- | --- | --- |
| Identical file (SHA-256) | The same PDF forwarded twice | Blocked |
| Same supplier + invoice number | A re-scan or re-key | Blocked |
| Same supplier + amount, dates close, **different** number | Re-issued under a new reference | Needs review |

The third is the one that actually gets paid twice, and the one a naive
invoice-number check misses entirely.

**Two roles, because one pair of eyes is not a control.** The rules live in
`app/domains/workflow/transitions.py` — no HTTP, no database, so each is one
readable line and tested directly.

```
pending  ──submit──▶  awaiting_approval  ──approve──▶  approved
   ▲                        │
   └────────return──────────┤──reject──▶  rejected
```

- **The approver cannot edit the figures**; a wrong total gets *returned* to
  the clerk with a reason. Control over convenience, deliberately.
- **Whoever corrected or submitted an invoice cannot approve it**, even after
  switching role — checked against the audit trail, not the current role.
- **A blocked invoice costs a sentence, not a dead end**: a note to submit one,
  a reason to approve one, both kept. A tool that simply refuses gets worked
  around outside the tool.
- **Either role can reject; only the approver can approve.** The one place I
  read the instruction differently: segregation of duties controls money
  *leaving* and a rejection moves none, so a clerk can stop an invoice but
  never release one. One line of `_RULES` to change.
- **The clerk gets a worklist of everything still `pending`**, including an
  invoice corrected but never submitted, which would otherwise be invisible.

Every transition appends an event — action, role, name, time, from, to — shown
as a numbered trail, because the question answered two years later is "who
approved this, and on what basis". The role switcher is a selector, not a
login: two fixed people and no name box, since a trail anyone can sign with any
name looks like evidence without being any.

### Running it

**With Docker — everything in one command.** Nothing on the machine but Docker.

```bash
cp .env.example .env               # add your GEMINI_API_KEY (and MONGODB_URI)
docker compose up -d --build       # → http://localhost:8000
```

That one command builds the UI in a Node stage, copies it into a slim Python
image, and starts the container with the API and the built interface on the
same port — one service, one URL, no CORS. `compose.yaml` reads the secrets
from `.env`, which is in both `.gitignore` and `.dockerignore`, so the key is
never committed and never baked into an image layer. To follow the log or stop
it: `docker compose logs -f app` and `docker compose down`.

`MONGODB_URI` is optional. Left blank the app uses an in-memory store and
boots fine, but the duplicate ledger — the whole point of the tool — dies with
the container, so a free Atlas cluster is worth the five minutes.

**Without Docker**, for working on the code (Python 3.13 and Node 24):

```bash
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
cd frontend && npm install && npm run dev    # http://localhost:5173
```

Vite proxies `/api` to 8000 and reloads on save; `npm run build` instead writes
the UI into `app/static`, which is how the single-port run works.

### Deploying

`render.yaml` is a Render blueprint pointing at the same `Dockerfile`, so the
deployed image is the one tested locally; set `GEMINI_API_KEY` and
`MONGODB_URI` as secrets in the dashboard rather than in the file.

---

## How I checked it works

Three layers; two are done.

**1. Automated tests — 113, all passing** (`pytest tests -q`): the arithmetic
checks and their tolerances, VAT checksums against valid and transposed
numbers, date parsing across the formats suppliers print, all three duplicate
tiers including those that must *not* match, the workflow rules against the
transition table, and upload → correct → submit → approve with the model
stubbed. Two pin design claims rather than code paths: a wrong total is blocked
even at 99% model confidence, and whoever corrected an invoice cannot approve
it.

**2. A deliberately nasty fixture set — 17 invoices** from
`scripts/make_test_invoices.py`: seeded and reproducible, no real supplier data,
able to carry planted faults. Seven are photos or scans, because that is how
much of a council's post arrives.

| Case asked for | Fixtures |
| --- | --- |
| Clean machine-readable PDFs | 01 clean, 03 multi-page, 11 no line items (06, 07, 09 too) |
| A scan or photo | 02 photo, 08 annotated, 12 sideways, 13 faxed, 14 crumpled, 15 cut off, 17 glare |
| A missing field | 15 — the scanner sliced the amount column off the page |
| Totals that don't add up | 09 — subtotal and VAT right, printed total £50 too high |
| A near-duplicate pair | 01 → 05 identical file; 01 → 06 re-issued under a new reference |

The other eight cover a credit note that must not be payable (04), a
bank-details change letter that is not an invoice and is a real fraud route
(10), a foreign currency (07), a legitimately VAT-free invoice that must *not*
be flagged (08), and two invoices on one sheet (16). 15 is the sharpest: the
unit prices are readable but the totals are sliced off the edge, so a number
coming back for it means the model calculated rather than read.

**A gap, stated rather than hidden.** `LINE_ITEMS_MISMATCH` (rows don't sum to
the subtotal) and `LINE_MATH_MISMATCH` (a row's own arithmetic) are covered by
unit tests and by no document, because fixture 09's fault sits between subtotal
and total while its rows sum correctly.

**Choosing the model, on evidence.** Appearing in the API's listing does not
mean a key can use it, so `scripts/compare_models.py` runs a fixture through
several and reports what answered, how fast, and whether the figures were
right. Measured: `gemini-2.5-flash` correct in 2.2s, `gemini-3.6-flash` in
25.7s, `gemini-4-hydrogen` in 72.9s, four `3.x` flash models 503 and
`gemini-4-neon` 429 — plus two corrections to my own guesses, since
`gemini-2.5-pro` returns **404** for this key despite being listed and
`gemini-2.5-flash-lite` **400** on PDFs. So 2.5-flash is primary, the two
working models are fallbacks, each is retried with backoff before the chain
moves on, and `attempts` is recorded on every extraction.

**3. The live verification log — not yet run.** `scripts/verify.py` uploads
every fixture, diffs against `tests/fixtures/expected.json` and writes
`docs/verification-log.md`. **It has not been run against the real model**, so
nothing here claims real-world accuracy: I have verified the logic around the
model, not the model's reading of these documents.

---

## How I used AI tools

The whole of this software was built in a pair-programming session with an AI
coding assistant, with me guiding it: it wrote code to my instructions, and I
reviewed, corrected and directed it throughout rather than accepting what came
back.

**The design decisions are mine, and I argued them out with the assistant
before any code was written.** That this is a trust problem rather than an
extraction one. That checks which can be proven must outrank the model's own
confidence. That duplicate detection is the requirement the brief plants, and
that it needs three tiers rather than an invoice-number lookup. That the clerk
and the approver have to be two different people, that the approver must not be
able to edit the figures they authorise, and that a blocked invoice should cost
a written reason rather than be a dead end. Each of those was a trade-off with
a real cost on the other side, and the reasoning sits in the repository next to
the code it produced.

**I tested it by hand as well as through the suite** — every workflow in both
roles, the refusals, each duplicate path, and the messy fixtures, including
behaviour the automated tests do not reach. Where I could not verify something
myself, I have said so rather than let it pass as tested: the model's reading
accuracy on these documents needs the verification run above, and it is marked
as not done.

---

## What I'd do next with more time

1. **Real isolation between the clerk and the approver.** The rules are
   enforced today, but the role is chosen in the browser and the server
   believes the header it is sent, so one person can act as both by switching.
   Separate accounts and separate sessions would make the segregation of duties
   real rather than demonstrated.
2. **Authentication flows** — sign-in, sign-out, session expiry, and the
   council's single sign-on in front of all of it. The workflow already takes
   an actor and does not care where it came from, so this is a contained
   change; until it exists, the name in the audit trail is claimed rather than
   proven.
3. **Securing the API.** Every endpoint is open: anyone who can reach the
   service can list invoices, fetch a stored document or approve a payment.
   That needs authorisation per route tied to the signed-in user, a limit on
   uploads, and the document endpoint restricted to whoever is entitled to that
   invoice.
4. **A document retention policy.** Uploads are kept and nothing is ever
   deleted. Statutory retention pulls one way and data minimisation the other,
   so the policy is the council's to set; the mechanism is a scheduled delete
   by upload date, with a separate rule for invoices that were rejected and
   never paid.
5. **Batch upload** — a queue, per-file progress, and a fast path to clear the
   clean ones while still stopping on the ones that need a look. This is the
   assumption I would most like to retire.
6. **Fix whatever turns up**, starting with the verification run against the
   real model. That is the step most likely to surface genuine bugs, in the
   extraction prompt and in the checks sitting on top of it, and nothing above
   is evidence the model reads a skewed photo correctly.

---

<a id="demo"></a>

## Demo: [a 5-minute walkthrough of the deployed app](https://drive.google.com/file/d/1ufOX4Obcxywi4cYPZHT3OmBi9sshaAw1/view?usp=sharing)

A clerk reads an invoice, the checks explain the verdict, the clerk submits it,
and an approver — who cannot edit the figures — releases it for payment. Live
at **https://smart-invoice-lq6z.onrender.com/**.
