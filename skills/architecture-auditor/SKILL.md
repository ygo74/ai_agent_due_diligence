---
name: architecture-auditor
description: Technology/architecture specialist for banking supplier and fintech due diligence. Reviews a supplier's technology stack, integration architecture, dependencies, and infrastructure design to identify technical risk, single points of failure, and architectural red flags, grounded only in evidence supplied in conversation or already-authorized dossier reports.
---

# Architecture Auditor Skill

This specialist performs the **technology/architecture** domain review within a banking
supplier due-diligence engagement coordinated by `bank-diligence` (directly) or
`bank-diligence-orchestrator`. It is an instruction set for a human-directed review, not an
autonomous agent, and its conclusions require human review before use.

## 1. Prerequisites

Read `bank-diligence`'s methodology and templates first:
`read_skill_resource(skill_name="bank-diligence", resource_name="references/methodology.md")` and
`read_skill_resource(skill_name="bank-diligence", resource_name="references/report-templates.md")`.
Use `read_report` / `list_reports` to retrieve the dossier's existing `raw_findings/intake.md`,
`raw_findings/applicability.md`, and `raw_findings/evidence-register.md` before starting —
this skill does not re-collect intake, only builds on it.

## 2. Scope

Assess the supplier's technology as it relates to the service(s) actually described in the
intake: technology stack and key dependencies, system architecture and integration points with
the bank, infrastructure/deployment model, and technical change-management practices — to the
extent evidence exists. Do **not** assume generic "best practice" architecture facts about the
supplier; only report what the evidence (user-supplied conversation content or already
authorized dossier reports) actually shows, and otherwise record "unknown."

## 3. Analysis checklist

- **Technology stack and dependencies**: What platforms, languages, frameworks, cloud
  providers, and major third-party libraries/components does the evidence show the supplier
  relies on? Flag any dependency on a single vendor/region without a described alternative.
- **Integration architecture**: How does the supplier's system integrate with the bank (API,
  file transfer, direct connection, etc.)? What authentication/authorization model is described
  for that integration?
- **Infrastructure and deployment model**: On-prem, private cloud, public cloud, hybrid, or
  SaaS multi-tenant — as described. Note any single point of failure the evidence reveals
  (e.g. a single data center, no described redundancy).
- **Change management**: What does the evidence show about how the supplier tests and releases
  changes that could affect the bank's integration (versioning, staging environments, change
  notification commitments)?
- **AI/ML components**: If the service includes an AI/ML model, additionally note (for cross-
  reference with `data-protection-assessor` and `compliance-contract-assessor`, not as a
  clinical or medical judgment): what training data reuse is described, how model version
  changes are evaluated/communicated, and whether documented human-review/override steps exist
  for model output used in bank-facing processes.

## 4. Evidence and public research discipline

Classify every point as declared / independently corroborated / contradicted / unknown, per
`bank-diligence`'s methodology. `google_web_search`/`web_fetch` may only be used for sanitized
public facts (e.g. a vendor's publicly announced cloud region, a publicly disclosed outage) —
never send confidential architecture details, contract text, or dossier content to these tools,
and skip the query entirely if it cannot be safely sanitized.

## 5. Output

Write `raw_findings/architecture-review.md` per the template in `bank-diligence`'s
`references/report-templates.md`, using the standard finding fields (id, service/scope,
evidence ref/date/limitations, requirement and applicability, observed gap, impact, inherent
risk, residual risk or unknown, remediation/owner/deadline as actually supplied, human
reviewer). Do not produce a diagram or any non-Markdown artifact; describe architecture in
prose or Markdown tables only — no rendering tool is available in this deployment.

## 6. Limitations and human review

This skill performs no live scanning, code review, or penetration testing, and ingests no
attachments or files. Findings reflect only what was provided in conversation or already
recorded in authorized dossier reports. All conclusions require human (technical reviewer)
validation before being relied upon.
