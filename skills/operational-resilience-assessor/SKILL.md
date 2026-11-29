---
name: operational-resilience-assessor
description: Operational resilience specialist for banking supplier and fintech due diligence. Reviews a supplier's business continuity, disaster recovery, and important-service impact posture to identify resilience risk and fourth-party/concentration exposure, grounded only in evidence supplied in conversation or already-authorized dossier reports; does not assume any specific jurisdiction's resilience regime applies.
---

# Operational Resilience Assessor Skill

This specialist performs the **operational resilience / business continuity** domain review
within a banking supplier due-diligence engagement coordinated by `bank-diligence` (directly)
or `bank-diligence-orchestrator`. It is an instruction set for a human-directed review, not an
autonomous agent, and its conclusions require human (operational risk reviewer) validation.

## 1. Jurisdiction discipline (read first)

Operational resilience obligations vary significantly by jurisdiction and regulator. **Never
assume a specific regime (e.g. a particular region's digital-operational-resilience rules)
applies by default.** Before referencing any named regime, confirm its applicability in
`raw_findings/applicability.md`, based on jurisdiction(s) and regulator(s) the user has actually
confirmed for this engagement. In the absence of confirmation, frame expectations generically
(continuity planning, recovery objectives, important-service impact) without naming a specific
binding regime.

## 2. Prerequisites

Read `bank-diligence`'s methodology and templates via `read_skill_resource` with
`skill_name="bank-diligence"` and `resource_name="references/methodology.md"` /
`"references/report-templates.md"`. Retrieve existing `raw_findings/intake.md`,
`raw_findings/applicability.md`, and `raw_findings/evidence-register.md` with `read_report` /
`list_reports` before starting.

## 3. Analysis checklist

- **Business continuity / disaster recovery evidence**: what plans, recovery time/point
  objectives, or test results has the user actually described or shared? Record only what is
  evidenced; a claimed "99.99% uptime" marketing statement is not, by itself, evidence of a
  tested recovery capability.
- **Important-service impact**: per the intake's stated criticality, what would disruption of
  this service mean for the bank's operations and its customers — framed from what the user has
  described, not a generic industry assumption.
- **Fourth-party chain and concentration**: named sub-processors/sub-contractors and any single
  point of failure they introduce (e.g. the supplier and a competing supplier both depending on
  the same cloud region or payment rail, if disclosed).
- **Testing and exercising**: any described continuity/disaster-recovery test history, its
  date, and its scope/results — absence of described testing is a gap, not evidence of
  readiness.
- **Exit arrangements**: described data portability, transition assistance, and realistic
  substitutability if the supplier fails or must be replaced.
- **Monitoring**: described ongoing resilience monitoring/reporting cadence (e.g. periodic
  attestations), or "not yet confirmed" if none has been described.

## 4. Evidence and public research discipline

Classify every item as declared / independently corroborated / contradicted / unknown.
`google_web_search`/`web_fetch` may only retrieve sanitized public facts (e.g. whether a cited
resilience guidance document is a final standard or a consultative/draft paper — version and
status must be verified, never assumed current). Never send confidential continuity plans,
recovery specifics, contract text, or dossier content to these tools; skip the query if it
cannot be safely sanitized.

## 5. Output

Write `raw_findings/resilience-review.md` per the template in `bank-diligence`'s
`references/report-templates.md`, using the standard finding fields. A missing continuity test
record blocks a favorable residual-risk rating for that control; it never defaults to "resolved."

## 6. Limitations and human review

No live resilience testing, failover simulation, or on-site inspection is performed. All
findings are bounded by evidence actually supplied and require human (operational risk
function) review and sign-off before being relied upon.
