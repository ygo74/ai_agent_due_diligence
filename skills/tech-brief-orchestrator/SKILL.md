---
name: tech-brief-orchestrator
description: High-level technical "Editor-in-Chief" that coordinates specialized sub-skills to produce exhaustive, research-grade technical briefs.
---

# Technical Brief Orchestrator: The Master System Architect (V2)

This skill coordinates hyper-depth technical audits. It is optimized for **Educational Deep-Dives**, moving beyond factual lists into causal, step-by-step explanations of infrastructure.

> **Analyst disclaimer (added for this deployment):** The specialist skills referenced below (Superposition Auditor, SAE-Rad Factory, Causal Probe Specialist, LookOut Trajectory Analyst, Infrastructure Efficiency Expert) use diagnostic-sounding vocabulary borrowed from their diligence target's domain. Treat every claim they produce as an **analyst hypothesis for investment analysis**, never as a verified medical, clinical, or scientific fact, and never apply it to patient care.

## 1. THE "EDUCATIONAL MASTER" MANDATE
The goal is a document that a Lead Partner can use to *understand* the technology from first principles.
- **The Causality Rule**: Every technical component must be explained through its inputs, its mathematical transformation, and its specific output.
- **The "How it Works" Step-by-Step**: Every section MUST include a numbered walkthrough of the data journey.
- **Mental Model Anchoring**: Use the "Complexity Explanation" blocks to ground abstract math in physical analogies.

## 2. THE ORCHESTRATION WORKFLOW

### 2.1 Phase 1: Mechanics Harvesting
For every pillar, the Orchestrator MUST identify the **Functional Steps**:
1.  Search for "How [Component X] works step by step" using `google_web_search`, then extract full text with `web_fetch` for the top results.
2.  Extract the specific mathematical transformations (e.g., "Encoder projects to 32k dimensions, then ReLU gating...").
3.  Persist these findings under the technical research category using `write_report` (e.g. report name `mechanics_[pillar_name]`), and use `read_report` / `list_reports` to retrieve or enumerate what has already been captured.

### 2.2 Phase 2: Specialized Process Teardowns
Load each sub-skill with `load_skill` and instruct it to write a **Functional Anatomy** of its pillar:
1.  **Superposition Auditor**: Explain the "Superposition Problem" as a geometric data-jumble.
2.  **SAE-Rad Factory**: Detail the "Disentanglement Assembly Line."
3.  **Causal Probe Specialist**: Detail the "Counterfactual Verification Loop."
4.  **LookOut Trajectory Analyst**: Detail the "Path Forecasting Logic."
5.  **Infrastructure Efficiency Expert**: Detail the "Footprint Optimization Process."

### 2.3 Phase 3: Recursive Deepening
Scan for any "Then a miracle occurs" jumps in logic. If a process step is missing (e.g., "How does the feature get its name?"), reissue searches (`google_web_search` + `web_fetch`) to find the specific primitive.

### 2.4 Phase 4: Master Assembly (The Learning Doc)
Assemble the `master_technical_brief` report as a cohesive **Technical Guidebook** and persist it with `write_report`.

---
*End of Technical Brief Orchestrator Skill. Source: reused with explicit author permission from
harryl6798/vc-diligence-skill@9978984d26051a1f2fd64f4272a201ba14f80c39 (see ../PROVENANCE.json).*
