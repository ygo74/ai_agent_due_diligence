---
name: bank-diligence-orchestrator
description: Coordinates the optional banking-supplier due-diligence specialist skills (architecture-auditor, cybersecurity-auditor, financial-viability-assessor, operational-resilience-assessor, data-protection-assessor, compliance-contract-assessor) to assemble a deeper, multi-domain supplier/fintech dossier on top of the bank-diligence baseline. Use when a deeper or higher-criticality review needs more than one domain specialist coordinated together, or when the parent deployment has enabled some but not all specialists and the user wants a consolidated status of what was and was not covered.
---

# Banking Supplier Due Diligence Orchestrator

This skill coordinates the **optional** domain specialists on top of the `bank-diligence`
baseline. It is itself an instruction set, not an autonomous agent — every output still
requires human review before use. It never grants an approval and never computes an
automatic numeric score.

## 1. Prerequisite

Always read `bank-diligence`'s references first, via `read_skill_resource(skill_name="bank-diligence", resource_name="references/methodology.md")` and
`read_skill_resource(skill_name="bank-diligence", resource_name="references/report-templates.md")`.
This orchestrator does not duplicate that methodology; it only sequences specialist work on top
of it.

## 2. Capability discovery — only load what is actually advertised

This deployment enables an explicit, parent-configured subset of skills. **Do not assume any
specialist is available.** Before attempting to delegate to a specialist:

1. Check which skills are actually advertised to you (the skills you can see via `load_skill`
   in your current tool/skill listing).
2. For each specialist in the table below that *is* advertised, load it with `load_skill` and
   proceed as instructed in §3.
3. For each specialist that is **not** advertised, do not simulate, guess, or approximate its
   analysis yourself under its name. Instead, **explicitly record the capability as disabled**
   in the dossier (see §4) and fall back to the `bank-diligence` baseline coverage for that
   domain only.

| Domain | Specialist skill | Output artifact |
|---|---|---|
| Technology / architecture | `architecture-auditor` | `raw_findings/architecture-review.md` |
| Cybersecurity | `cybersecurity-auditor` | `raw_findings/cybersecurity-review.md` |
| Financial viability of the supplier | `financial-viability-assessor` | `raw_findings/financial-viability-review.md` |
| Operational resilience / business continuity | `operational-resilience-assessor` | `raw_findings/resilience-review.md` |
| Data protection / privacy | `data-protection-assessor` | `raw_findings/data-protection-review.md` |
| Compliance & contractual terms | `compliance-contract-assessor` | `raw_findings/compliance-contract-review.md` |

## 3. Delegation workflow

For each advertised specialist to use:

1. Confirm `raw_findings/intake.md`, `raw_findings/applicability.md`, and
   `raw_findings/evidence-register.md` already exist for the dossier (via `list_reports` /
   `read_report`); if `bank-diligence` has not yet produced them, instruct that the baseline
   phases run first — specialists build on that shared intake, they do not re-collect it.
2. Load the specialist with `load_skill` and have it read the existing intake/evidence/
   applicability reports, perform its domain-specific analysis using only the same evidence
   sources (user conversation and already-authorized dossier reports — no new connectors, no
   scans), and write its domain review artifact with `write_report`.
3. Record in `raw_findings/evidence-register.md` any new evidence items the specialist
   introduces, maintaining the same declared / independently corroborated / contradicted /
   unknown classification.

## 4. Capability status record

Maintain (update, do not silently omit) a capability status block inside
`deliverables/review-handoff.md`, e.g.:

```markdown
## Specialist capability status
- architecture-auditor: enabled — see raw_findings/architecture-review.md
- cybersecurity-auditor: enabled — see raw_findings/cybersecurity-review.md
- financial-viability-assessor: disabled in this deployment — domain covered only at bank-diligence baseline level; deeper review not performed
- operational-resilience-assessor: disabled in this deployment — domain covered only at bank-diligence baseline level
- data-protection-assessor: enabled — see raw_findings/data-protection-review.md
- compliance-contract-assessor: disabled in this deployment — domain covered only at bank-diligence baseline level; legal/contract specifics still require qualified legal review
```

The block above illustrates possible availability, not this deployment's actual configuration.
Record availability separately from actual review status (not started / partial / completed with
limitations), artifact reference, evidence coverage and pending human validation. An enabled skill
is not a completed review. This status must always be explicit in the handoff — never leave a
reader to assume full specialist coverage occurred when it did not.

## 5. Final assembly

After specialist review artifacts are gathered (or explicitly marked disabled), update
`deliverables/diligence-report.md`, `deliverables/risk-register.md`,
`deliverables/remediation-plan.md`, and `deliverables/review-handoff.md` per the templates in
`bank-diligence`'s `references/report-templates.md`, merging specialist findings using the
standard finding fields. Critical unresolved issues from any domain (enabled or baseline-only)
still block a favorable recommendation per the methodology's human-decision-gate rules.

## 6. Limitations and human review

This orchestrator sequences instructions for human analysts to follow; it runs no scans, no
live verification, and no autonomous decisioning. All consolidated outputs require explicit
human review and sign-off, and must state which domains received specialist-level review versus
baseline-only coverage.
