# Report Templates Reference — Banking Supplier Due Diligence

This reference defines the stable artifact names and section headings used by `bank-diligence`,
`bank-diligence-orchestrator`, and the specialist skills. Write each artifact with `write_report`
using the exact `relative_path` shown (always under `raw_findings/` or `deliverables/`, Markdown
only). There is **no fixed page count or length mandate** — write as much or as little as the
evidence supports; do not pad sections to reach a target length, and do not produce any output
format other than Markdown (no PDF, no diagrams, no binary attachments).

Every artifact must end with a **Limitations and human review** section restating: evidence
source(s) used, what was out of scope, and that the content requires human review before being
acted on.

## raw_findings/intake.md

```markdown
# Intake — <supplier/engagement name>
## Supplier identification (as stated)
## Service(s) provided to the bank
## Stated criticality
## Data categories and volumes (as described)
## Deployment/delivery model
## Named sub-processors / fourth parties
## Contract status
## Jurisdiction(s) and regulator(s) asserted by the user
## Bank legal entity, service/risk owners, assessment date and intended decision
## Processing, backup and support locations; bank/customer impacts
## Supplied bank policies/risk appetite (version, thresholds, reviewers)
## Review scope, exclusions and authorized evidence-request channels
## Known prior incidents/audits/certifications (as mentioned)
## Open intake questions (not yet answered)
## Limitations and human review
```

## raw_findings/evidence-register.md

```markdown
# Evidence register — <supplier/engagement name>
## Evidence items
| id | item | source (conversation / dossier report ref) | date/vintage | classification (declared / independently corroborated / contradicted / unknown) | scope/limitations |
## Contradictions identified
## Items marked unknown/absent (open gaps)
## Limitations and human review
```

## raw_findings/applicability.md

```markdown
# Applicability register — <supplier/engagement name>
## Candidate frameworks/standards/licensing regimes considered
| framework/policy | category (law / supervisory expectation / voluntary standard / bank policy) | source/version/date | status as checked | service/entity scope | applicability (confirmed-applicable / not-applicable / unconfirmed) | evidence/basis | responsible human reviewer |
## Fintech/payment licensing applicability (per confirmed service and jurisdiction)
## Frameworks explicitly NOT assumed to apply (and why)
## Open applicability questions pending user/regulatory confirmation
## Limitations and human review
```

## raw_findings/architecture-review.md (architecture-auditor output)

```markdown
# Architecture review — <supplier/engagement name>
## Scope of technical review
## Technology stack and dependencies (as evidenced)
## Architecture patterns and integration points
## Findings (standard fields)
## Limitations and human review
```

## raw_findings/cybersecurity-review.md (cybersecurity-auditor output)

```markdown
# Cybersecurity review — <supplier/engagement name>
## Scope of cybersecurity review
## Security governance and accountability
## Technical controls reviewed (as evidenced)
## Incident history and response capability (as evidenced)
## Findings (standard fields)
## Limitations and human review
```

## raw_findings/financial-viability-review.md (financial-viability-assessor output)

```markdown
# Financial viability review — <supplier/engagement name>
## Scope of financial review
## Financial evidence reviewed (as supplied)
## Viability indicators and concerns
## Findings (standard fields)
## Limitations and human review
```

## raw_findings/resilience-review.md (operational-resilience-assessor output)

```markdown
# Operational resilience review — <supplier/engagement name>
## Scope of resilience review
## Business continuity / disaster recovery evidence (as evidenced)
## Important-service impact and recovery expectations
## Findings (standard fields)
## Limitations and human review
```

## raw_findings/data-protection-review.md (data-protection-assessor output)

```markdown
# Data protection review — <supplier/engagement name>
## Scope of data protection review
## Data flows and categories (as described)
## Data protection controls and commitments (as evidenced)
## Cross-border/sub-processor data flow considerations
## Findings (standard fields)
## Limitations and human review
```

## raw_findings/compliance-contract-review.md (compliance-contract-assessor output)

```markdown
# Compliance & contract review — <supplier/engagement name>
## Scope of compliance/contractual review
## Regulatory/licensing points flagged for legal/compliance confirmation
## Contractual terms flagged for qualified legal review (not a legal opinion)
## Findings (standard fields)
## Limitations and human review
```

## deliverables/diligence-report.md

```markdown
# Banking supplier due diligence report — <supplier/engagement name>
## Executive summary
## Engagement scope and applicability summary
## Domain findings summary (technology, cybersecurity, resilience, data protection, compliance/contract, financial viability)
## Governance, criticality, fourth-party and concentration summary
## Critical unresolved issues — favorable recommendation blocked until resolved and reviewed
## Specialist availability, actual completion/evidence coverage and human-review status
## Draft qualitative recommendation (favorable / conditional / unfavorable / insufficient evidence) with rationale — not an approval; conditional does not authorize onboarding or risk acceptance
## Limitations and human review
```

## deliverables/risk-register.md

```markdown
# Risk register — <supplier/engagement name>
| id | service/scope | evidence ref/date/limitations | requirement and applicability | observed gap | impact | inherent risk | residual risk or unknown | remediation/owner/deadline (supplied or "not yet committed") | human reviewer |
## Limitations and human review
```

## deliverables/remediation-plan.md

```markdown
# Remediation plan — <supplier/engagement name>
## Remediation items (owner/deadline only if actually supplied)
## Items with no committed owner/deadline yet (explicitly flagged)
## Re-verification approach for closed items
## Limitations and human review
```

## deliverables/review-handoff.md

```markdown
# Review handoff — <supplier/engagement name>
## Summary of what this dossier does and does not establish
## Required human decision gates (who decides what)
## Outstanding critical unresolved issues
## Monitoring and exit expectations (as confirmed, or flagged as not yet confirmed)
## Explicit statement: this output requires human review and sign-off before any action
## Limitations and human review
```
