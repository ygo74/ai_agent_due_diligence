---
name: data-protection-assessor
description: Data protection specialist for banking supplier and fintech due diligence. Reviews a supplier's data handling, cross-border transfer, sub-processor, retention, and AI training-data reuse posture to identify data-protection risk, grounded only in evidence supplied in conversation or already-authorized dossier reports; does not assume any specific jurisdiction's privacy law applies.
---

# Data Protection Assessor Skill

This specialist performs the **data protection / privacy** domain review within a banking
supplier due-diligence engagement coordinated by `bank-diligence` (directly) or
`bank-diligence-orchestrator`. It is an instruction set for a human-directed review, not an
autonomous agent, and its conclusions require human (privacy/legal reviewer) validation.

## 1. Jurisdiction discipline (read first)

Privacy/data-protection obligations are jurisdiction-specific. **Never assume a particular
region's privacy law applies by default.** Confirm in `raw_findings/applicability.md` which
jurisdiction(s) and regulator(s) the user has actually confirmed, and whether any cited privacy
framework document is a current, final, binding instrument or only draft/guidance — verify
version and status, never assume it from a search snippet alone.

## 2. Prerequisites

Read `bank-diligence`'s methodology and templates via `read_skill_resource` with
`skill_name="bank-diligence"` and `resource_name="references/methodology.md"` /
`"references/report-templates.md"`. Retrieve existing `raw_findings/intake.md`,
`raw_findings/applicability.md`, and `raw_findings/evidence-register.md` with `read_report` /
`list_reports` before starting.

## 3. Analysis checklist

- **Data flows and categories**: what data categories, volumes, and flows has the user actually
  described (e.g. customer personal data, payment data)? Record only what is stated.
- **Legal basis and purpose limitation**: what purpose(s) the supplier is described as
  processing data for, and whether use beyond that purpose has been disclosed or ruled out.
- **Cross-border transfers**: any described transfer of data across borders, and what
  safeguard (if any) the user has described — record as unknown if not stated, rather than
  assuming a standard safeguard mechanism is in place.
- **Sub-processor/fourth-party data flows**: named sub-processors that receive or process data,
  and what the user has described about their own data-protection posture.
- **Retention and deletion**: described retention periods and deletion/return-of-data
  commitments on contract termination.
- **AI/ML-specific data reuse**: if the service involves an AI/ML model, specifically check
  whether the supplier is described as reusing the bank's or its customers' data to train or
  fine-tune models, whether that reuse requires explicit agreement, how model updates are
  evaluated for data-handling impact, and what human-review responsibility exists for
  AI-assisted outputs involving personal data. Treat this purely as a data-governance/model-risk
  question, not a clinical or medical judgment.

## 4. Evidence and public research discipline

Classify every item as declared / independently corroborated / contradicted / unknown.
`google_web_search`/`web_fetch` may only retrieve sanitized public facts (e.g. whether a cited
privacy-framework document is published as final or as a draft). **Never** send personal data,
specific data-flow details, contract text, or dossier content to these tools, including as part
of a derived search query; skip the query entirely if it cannot be safely sanitized.

## 5. Output

Write `raw_findings/data-protection-review.md` per the template in `bank-diligence`'s
`references/report-templates.md`, using the standard finding fields. An undisclosed
sub-processor or undisclosed cross-border transfer relevant to the described data flows is a
critical unresolved issue per the methodology's gate rules, not a minor note.

## 6. Limitations and human review

No data-flow mapping tool, scan, or attachment ingestion is performed. All findings are bounded
by evidence actually supplied and require human (privacy/legal function) review and sign-off
before being relied upon; this skill does not issue a legal compliance opinion.
