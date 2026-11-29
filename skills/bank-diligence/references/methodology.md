# Methodology Reference — Banking Supplier Due Diligence

This reference supports the `bank-diligence` skill and the specialist skills it coordinates
(`architecture-auditor`, `cybersecurity-auditor`, `financial-viability-assessor`,
`operational-resilience-assessor`, `data-protection-assessor`, `compliance-contract-assessor`),
loaded directly or via `bank-diligence-orchestrator`. It is a **generic, jurisdiction-agnostic
baseline**. No named law, regulator, or standard is assumed applicable anywhere in this
document — every reference to a framework below is illustrative only and must be checked for
actual, current applicability during Phase 2 (Applicability register) of every engagement.

## 1. Scoped intake fields

Record only values actually supplied by the user; mark anything else `unknown`:

- Supplier legal name, claimed registration jurisdiction/number, ownership/group structure as stated.
- Service(s) the supplier provides to the bank, in the bank's own words.
- Stated criticality/importance of the service to the bank's operations and customers.
- Data categories and approximate volumes/sensitivity involved (as described by the user).
- Deployment/delivery model (e.g. on-prem, cloud, SaaS, co-location) as described.
- Named sub-processors / fourth parties, if any were mentioned.
- Contract status: new, renewal, in force, under renegotiation; renewal/expiry date if known.
- Jurisdiction(s) and regulator(s) the user asserts are relevant to the bank and to the supplier.
- Known prior incidents, audits, or certifications the user has mentioned.
- Bank legal entity, accountable service/risk owners, assessment date and intended decision.
- Processing, backup and remote-support locations; business processes and customer impacts.
- Bank policies/risk appetite supplied, policy versions and required review/approval roles.
- Scope of this review, exclusions and agreed evidence-request channels (no new connector).

## 2. Evidence-quality scale (qualitative, provisional)

Use these four labels only — never a numeric confidence score, and never a "no fake
institution policy" placeholder (do not invent a certifying body, auditor, or regulator name
to fill a gap):

1. **Declared** — the supplier or user asserts this; no independent corroboration yet.
2. **Independently corroborated** — confirmed via a source independent of the supplier's own
   assertion (e.g. a public regulatory register, a named independent audit report the user has
   shared, or a second, unrelated source).
3. **Contradicted** — two or more sources conflict; record both and flag for resolution.
4. **Unknown/absent** — no evidence exists yet. This is a **gap to close**, not a pass and not
   a fail. Never let an absent document silently default to either outcome.

Every evidence entry also records: date/vintage (evidence can go stale — a two-year-old
certificate is not current evidence of today's control), and scope limitations (what the
evidence does and does not cover — e.g. a SOC 2 report scoped to one data center does not
speak to another).

Public marketing material, a logo, or a claimed-certification badge is **never**, by itself,
evidence of current effectiveness or compliance. Check the underlying certificate/audit report's
issuer, authenticity, scope, period, exclusions, exceptions and follow-up. A certificate may
support certification status; it does not prove every control operates effectively today or
that every applicable law is satisfied. A supplier-provided report is not independent merely
because it repeats an external auditor's name; distinguish its stated author from whether its
authenticity and conclusions have actually been corroborated.

## 3. Risk scale (qualitative, inherent / residual)

Use a simple qualitative scale consistently across the dossier, e.g. **Low / Medium / High /
Critical**, applied descriptively (not as an automatically computed numeric score that would
function as an approval or rejection):

- **Inherent risk**: the risk of the service/activity before considering any control, based on
  criticality to the bank/customers, data sensitivity, and exposure (e.g. internet-facing vs.
  isolated, volume of affected customers).
- **Residual risk**: the risk remaining *after* accounting only for **documented, evidenced**
  controls. If the evidence needed to assess a control is missing or contradicted, residual
  risk is recorded as **"unknown — insufficient evidence"**, never silently assumed low.
  A missing control is a gap (pushes toward higher/unknown residual risk); a missing
  *document* about an otherwise plausible control is also a gap, not a presumption that the
  control exists.

No numeric score produced anywhere in this workflow is, or substitutes for, an approval,
rejection, or procurement decision. Scores (where used at all) are descriptive inputs to a
human decision, never the decision itself.

## 4. Applicability register method

For every candidate regulatory framework, standard, certification scheme, or licensing regime
that could plausibly be relevant (named by the user, or surfaced during research):

1. Record the framework's name and a brief description of what it covers.
2. Record its **current status** as actually checked (e.g. "in force", "consultative /
   non-final", "voluntary guidance, not law", "superseded version"), rather than assumed.
   When citing an external reference, independently verify version/status before applying it —
   do not assume a search result reflects the current, final text.
3. Record **applicability** to this specific engagement: confirmed-applicable,
   not-applicable, or unconfirmed — and the basis (e.g. "user confirmed the supplier is
   licensed as a payment institution in jurisdiction X", or "unconfirmed — awaiting user
   input").
4. Frameworks and standards are **not interchangeable or automatically binding on each
   other**. A cybersecurity framework is not automatically a legal requirement; a resilience
   guidance paper is not automatically a binding rule; a privacy framework draft is not
   automatically the privacy law in force. Treat each framework's legal/regulatory status as
   its own fact to verify, never inferred from another framework's status. Distinguish binding
   law, supervisory expectations, voluntary standards and internal bank policy. Record the
   source/version, effective date if known, service/entity scope and responsible human reviewer;
   a user assertion starts the inquiry but does not by itself verify legal applicability.
5. Determine fintech/payment licensing applicability **per the specific service actually
   provided and the jurisdiction(s) actually confirmed** — never assume a license requirement
   (or its absence) generically; state "unconfirmed" if the user has not supplied enough
   jurisdictional detail to determine this.

## 5. Critical unresolved issues and human decision gates

A finding is a **critical unresolved issue** when: residual risk is "unknown — insufficient
evidence" for a service the user has described as critical/important, or when evidence is
directly contradicted on a material point, or when a clearly required disclosure (e.g. a named
sub-processor relevant to data flows) has not been provided despite being requested.

**Any open critical unresolved issue blocks a favorable recommendation.** The deliverable must
say so explicitly rather than issuing a qualified "pass." Favorable, conditional, and
unfavorable recommendations are all valid outputs — fabricating a "pass" to avoid a
conditional/unfavorable conclusion is never acceptable.

Every deliverable must include explicit **human decision gates**: who needs to decide what
(e.g. "Risk Owner to accept residual risk X", "Legal to confirm contractual clause Y meets
requirement Z", "Compliance to confirm licensing status before go-live"). This skill proposes
inputs to those decisions; it does not make them.

## 6. Governance, criticality, and chain-of-risk checklist

For every domain assessment, cover (recording "unknown" where evidence is insufficient):

- **Governance and accountability**: who at the supplier and at the bank owns this service and
  its risk; is there a named accountable owner on each side.
- **Inherent criticality / important service**: how the user has described the service's
  importance, and the plausible impact on the bank and its customers if it fails or is
  breached.
- **Fourth-party chain and concentration**: sub-processors/sub-contractors named by the user or
  disclosed by the supplier; concentration risk if multiple critical services rely on the same
  underlying fourth party.
- **Exit and substitutability**: what the user knows about contractual exit rights, data
  portability/return/deletion commitments, and realistic time/cost to switch providers.
- **Ongoing monitoring**: what monitoring/reporting cadence the user describes as already in
  place (e.g. periodic attestations, SLA reporting, incident notification duty) — record as
  "unknown/not yet defined" if none has been described, rather than assuming a standard cadence.

## 7. Monitoring and exit — baseline expectations to check, not assume

Document whatever ongoing monitoring and exit arrangements the user actually describes.
Typical elements to ask about (never assert that these exist without confirmation): periodic
re-assessment cadence, right-to-audit or audit-report-receipt terms, incident/breach
notification obligations and their actual trigger thresholds and timelines (as stated in the
contract, not a generic industry rule of thumb), and a documented exit plan. If the user has
not supplied this, record "not yet confirmed" rather than inferring it from framework
boilerplate.

## 8. Baseline domain questionnaire (available without optional specialists)

For each domain, ask the questions relevant to the scoped service, request the described evidence
through the authorized conversation/report channel, record missing evidence and assess its impact.
These are questions, not claims that controls exist or mandatory legal requirements. Use the bank's
confirmed policies for thresholds; where absent, mark the expectation provisional for human review.

| Domain | Questions and evidence to request |
|---|---|
| Technology | What are the bank integration points, trust boundaries, tenant isolation, dependency versions/support and capacity constraints? Request a sanitized architecture/flow description, dependency inventory, change/release evidence and relevant performance results. Identify end-of-support components and single points of failure; do not equate no documentation with a confirmed design defect. |
| Cybersecurity | How are identities, privileged access, service credentials and secrets managed, including MFA and access reviews? Ask about encryption/key ownership, segregation, logging/detection, incident response, secure development and vulnerability/patch remediation. Request scoped audit/test summaries, exceptions and closure evidence; certificates alone are not operating-control evidence. |
| Resilience | Which bank/customer services depend on this supplier? Compare supplied bank impact tolerances with contracted and evidenced recovery objectives (RTO/RPO), not uptime alone. Request dated recovery/restore exercises, scenarios/results/open actions, incident communication and tested exit/substitution arrangements. Consider cyber outage, fourth-party failure, staff/site loss and correlated concentration. |
| Data protection | What data is processed, for what purposes, by which legal roles and at which processing/backup/support locations? Ask about minimization, retention/deletion including backups, sub-processors/transfers, rights-request assistance and incident obligations under confirmed regimes. Request sanitized flow/processing and contractual summaries; do not request unnecessary personal records. |
| Compliance/contract | Confirm entities, actual regulated service and whether licensing/outsourcing duties need expert review. Request relevant contract excerpts on service scope/SLAs, audit and regulator access, incident cooperation, subcontracting/change rights, confidentiality, liabilities, termination/transition and data return. Flag clauses requiring legal interpretation; no notification or filing is performed. |
| Financial viability | Request dated financial summaries for the correct legal entity, audit/going-concern qualifications, cash/liquidity, cash flow, debt/refinancing, concentration and committed funding/support. Distinguish announced funding from available cash and parent promises from evidenced commitments. State service-continuity impact and missing finance evidence, not a credit decision. |

For AI vendors, additionally ask about training-data provenance and customer-data reuse, retention
of prompts/outputs, model/version changes, evaluation and incident history, output reliability,
human oversight, harmful bias/fairness and use restrictions relevant to the bank's actual use.
Record dependencies and cross-domain risks once with linked findings rather than double-counting.

An optional specialist's **enabled** status is not proof that a review has been performed. Track
availability separately from completion (not started / partial / completed with limitations),
evidence coverage and human validation. If a critical domain lacks required evidence or expert
review, record the blocked decision gate rather than declaring the baseline sufficient.
