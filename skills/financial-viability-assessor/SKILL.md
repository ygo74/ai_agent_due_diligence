---
name: financial-viability-assessor
description: Financial viability specialist for banking supplier and fintech due diligence. Reviews a supplier's financial stability and sustainability indicators (as disclosed) to flag going-concern or capacity risk relevant to continuity of the supplied service, grounded only in evidence supplied in conversation or already-authorized dossier reports; produces no credit rating, loan decision, or automatic approval.
---

# Financial Viability Assessor Skill

This specialist performs the **financial viability of the supplier** domain review within a
banking supplier due-diligence engagement coordinated by `bank-diligence` (directly) or
`bank-diligence-orchestrator`. It is an instruction set for a human-directed review, not an
autonomous agent, and its conclusions require human (financial/risk reviewer) validation.

## 1. Out-of-scope boundary (read first)

This skill assesses whether a **supplier** is likely to remain financially capable of
delivering a service to the bank. It is **not** a banking credit or loan underwriting tool, not
a bank M&A valuation tool, and not an AML/KYC client-onboarding process. Any legal-entity check
performed here is limited to **supplier governance identity** (is this the entity it claims to
be), not client due diligence.

## 2. Prerequisites

Read `bank-diligence`'s methodology and templates via `read_skill_resource` with
`skill_name="bank-diligence"` and `resource_name="references/methodology.md"` /
`"references/report-templates.md"`. Retrieve existing `raw_findings/intake.md` and
`raw_findings/evidence-register.md` with `read_report` / `list_reports` first.

## 3. Analysis checklist

- **Financial evidence actually supplied**: e.g. user-shared summaries of audited financials,
  funding history, credit references, or payment history with the bank — only what has been
  provided. Do not search for, estimate, or infer private financial figures from unrelated
  public signals; if no financial evidence has been supplied, record it as unknown and request
  it, rather than substituting a public-market proxy.
- **Going-concern indicators**: any disclosed signals (e.g. described liquidity concerns, loss
  of major customers, restructuring) that the user has actually mentioned — never speculate
  beyond what is stated.
- **Dependency concentration**: how reliant the supplier appears to be, per the evidence, on
  revenue from the bank itself or from a small number of large clients (concentration risk to
  the supplier's own viability).
- **Group/ownership structure**: as declared by the user, any parent-company support
  commitments (e.g. guarantees) that have actually been described and evidenced.
- **Impact framing**: for a critical/important service, what would supplier financial distress
  mean for continuity of the bank's service, and is an exit/substitution plan described.

## 4. Evidence and public research discipline

Classify every item as declared / independently corroborated / contradicted / unknown.
`google_web_search`/`web_fetch` may only be used for sanitized, already-public facts (e.g. a
public registry filing status, a publicly reported funding round, a public insolvency notice).
Never send the bank's own financial terms with the supplier, contract pricing, or any dossier
content to these tools; skip the query if it cannot be safely sanitized.

## 5. Output

Write `raw_findings/financial-viability-review.md` per the template in `bank-diligence`'s
`references/report-templates.md`, using the standard finding fields. Never issue a credit
rating, numeric score used as an approval, or loan/credit recommendation — only a qualitative
assessment of viability-related risk to service continuity, paired with its evidentiary basis.

## 6. Limitations and human review

No financial-statement audit, live registry lookup beyond sanitized public search, or
credit-bureau access is performed. All findings are bounded by evidence actually supplied and
require human (finance/risk function) review and sign-off before being relied upon.
