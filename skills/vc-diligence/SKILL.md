---
name: vc-diligence
description: An exhaustive, enterprise-grade Venture Capital due diligence skill. Provides a massive, multi-stage workflow covering deep technical research, precise search methodologies, legal/commercial risk auditing, and report synthesis for any industry, using dossier report tools instead of a shell.
---

# VC Diligence Skill: The Ultimate Lead Partner Framework (V26 - Master Synthesis, MAF Edition)

This is the definitive handbook for executing the `vc-diligence` skill. It combines **Recursive Hypothesis-Driven Discovery** with **Hyper-Depth Content Harvesting**, **Specialized Architecture Auditing**, **Product-Market Fit (PMF) Leveling**, and a **Formal Visual Argumentation Specification** (text-only in this deployment). The goal is to produce an **intimate, 30+ page master audit** that identifies the technical plumbing, commercial moats, and legal red-flags of any startup.

## 0. PREREQUISITES & CAPABILITIES (CRITICAL — READ FIRST)

This deployment adapts the original skill to the tools actually available in this agent:

1.  **Skill loading**: Use the `load_skill` tool (the MAF equivalent of the Gemini-style skill-invocation tool used in the original skill) to load any of the specialist skills referenced below (`architecture-auditor`, `tech-brief-orchestrator`, and the five technical-pillar specialists).
2.  **Web research**: Use the `google_web_search` tool for discovery queries and the `web_fetch` tool to extract full page content. These are the only research tools available; there is no generic `run_shell_command`, `curl`, or Serper API integration in this deployment.
3.  **Dossier filesystem replacement**: There is no shell and no filesystem access. Use these tools instead of `mkdir`/`bash`/raw file writes:
    - `initialize_dossier` — creates the dossier workspace for a diligence engagement (replaces `mkdir -p diligence_[startup_name]/...`).
    - `write_report` — persists a named report/section under a category (replaces writing files under `raw_findings/...` or `deliverables/...`).
    - `read_report` — retrieves a previously written report/section by name (replaces `cat`/reading a raw-finding file back).
    - `list_reports` — enumerates what has already been captured for the current dossier (replaces `ls`).
4.  **Diagrams are explicitly unavailable.** This deployment has **no Excalidraw renderer, no Playwright/Chromium, no PNG generation, and no absolute local filesystem paths** (the original skill referenced a macOS path such as `/Users/<user>/.agents/skills/excalidraw-diagram/references/render_excalidraw.py`, which does not exist here and must never be referenced or assumed). Wherever the original workflow called for generating or rendering an Excalidraw diagram, this version instead produces a **Visual Design Specification (VDS)** as a structured markdown/table artifact persisted with `write_report`. Never promise, describe, or imply that an actual image was produced — only the text specification exists.
5.  **Image/visual-asset acquisition is explicitly unavailable.** There is no Serper API, no `curl`, and no image download/verification pipeline. Skip any step that calls for fetching founder headshots or other images; note in the report that visual asset acquisition was out of scope for this deployment.
6.  **Specialized Agents**:
    - Load `architecture-auditor` for Phase 4 & 10.5 (Technical Teardown and the VDS).
    - Load `tech-brief-orchestrator` to coordinate the five technical-pillar specialists for deep technical learning docs.

---

## 1. THE "HYPER-DEPTH" ANALYST MINDSET

### 1.1 The 30-Page Master Mandate
A brief summary is a failure. You are building an exhaustive legal and commercial case.
- **The Isomorphism Principle**: Diagram *specifications* must convey business logic through structure, not just labels. If you remove the text, the described shape/structure should still carry the meaning.
- **The Education Test**: Could someone learn something concrete from the specification? It must describe actual formats, real event names, and concrete examples.
- **The Traceability Rule**: Every claim MUST be backed by a link or a raw finding report.
- **Fact-Dense Writing**: Omit fluff. Use metrics, specific library names, and exact pricing.
- **Exhaustive Extraction**: Use `web_fetch` on 10-20 sources per wave. **Snippets are insufficient.** You MUST extract full text to construct detailed feature breakdowns.
- **The Search-to-Fetch Ratio**: For every turn that includes a `google_web_search`, you MUST execute a corresponding `web_fetch` turn for the top 3-5 high-signal results.

### 1.2 The "Proxy Research" Principle
If direct information about a startup is scarce (e.g., stealth), you MUST research the **ecosystem proxies**:
- **Technology Proxies**: Research the benchmarks of the specific tools/frameworks they use.
- **Personnel Proxies**: Research the "Success Patterns" of the companies the founders came from.
- **Competitor Proxies**: Perform deep teardowns of incumbents to identify the *exact* "White Space" the startup is filling.

---

## 2. TABLE OF CONTENTS
1. Phase 0: Workspace Initialization (Dossier Tools)
2. Phase 1: Objective-Oriented Recursive Search & Content Harvesting
3. Phase 2: MCP Service Discovery & Third-Party Intelligence
4. Phase 3: The Founder Alpha & Team Audit
5. Phase 4: Specialized Technical Teardown (Architecture Auditor)
6. Phase 5: Product-Market Fit (PMF) Audit & Leveling
7. Phase 6: Commercial, Financial & Unit Economic Diligence
8. Phase 7: Market Dynamics, Competitive Moats & Exit Benchmarks
9. Phase 8: The AI Impact & Industry Trend Analysis
10. Phase 9: The Master VC Diligence Questionnaire (Exhaustive)
11. Phase 10: Legal, Regulatory & Governance Risk Auditing
12. Phase 10.5: Formal Visual Design Specification (text-only)
13. Phase 11: Visual Asset Acquisition — **explicitly unavailable in this deployment**
14. Phase 12: Synthesis - Master Deliverables Protocol
15. Phase 12.5: The Iterative Master Expansion Step
16. Phase 12.6: Technical Context Gap-Filling (Deep Dive Expansion)
17. Phase 13: Advanced Visual Argumentation — **specification only, no rendering**
18. Phase 14: Formatting Audit (Tables vs. Bullets)
19. Phase 15: Final Holistic Synthesis & Conviction Scoring
20. Phase 16: Final Quality Assurance & Hand-off

---

## 3. PHASE 0: WORKSPACE INITIALIZATION (DOSSIER TOOLS)

Call `initialize_dossier` once per engagement, naming the startup, to set up the logical workspace that the rest of this skill will write into (this replaces the original `mkdir -p diligence_[startup_name]/{raw_findings/{team,tech,market,legal},diagrams,deliverables,assets}` shell commands). Use consistent category names such as `team`, `tech`, `market`, `legal`, `diagrams` (VDS specs, not images), and `deliverables` when calling `write_report`, so later phases (and `list_reports`) can retrieve them.

---

## 4. PHASE 1: OBJECTIVE-ORIENTED RECURSIVE SEARCH & CONTENT HARVESTING

### 4.1 The Wave-Based Discovery Objectives (Hyper-Depth)

**Wave 0: Product DNA & User Persona (The Foundation)**
- **Central Question**: "What exactly is the product, how does it function for the end-user, and who are the core personas it serves?"
- **Guiding Mandate**: Understand the 'Jobs to be Done' before auditing the 'Right to Win'.
- **Discovery Specifics**: Feature inventory, user personas (Economic Buyer vs. Daily User), UX/Workflow mapping, and core value prop.
- **Example Evidence**: A 'How it Works' page; a user manual; onboarding tutorials; detailed customer testimonials.

**Wave 0.5: Product-Market Fit (PMF) Audit**
- **Central Question**: "At what level of PMF is this startup currently operating (Level 1–4), and what are the signals of satisfaction, demand, and efficiency?"
- **The PMF Method (First Round Framework)**:
    - **Level 1 (Nascent)**: Solving a problem for 3-5 customers. Qualitative: "The Grind."
    - **Level 2 (Developing)**: Scalable sales channel emerging. Qualitative: "Lite PMF."
    - **Level 3 (Strong)**: Floodgates open. Efficiency + GTM refinement. Qualitative: "The Geyser."
    - **Level 4 (Extreme)**: Categorical dominance. Global expansion.
- **Discovery Specifics**: Retention/Usage depth (Satisfaction), Sales velocity/Inbound (Demand), Magic Number/Burn Multiple (Efficiency).

**Wave 1: Identity, Trajectory & Capital Structure**
- **Central Question**: "Who is this company at its core, how much capital have they consumed, and what is their growth velocity?"
- **Discovery Specifics**:
    - **Legal Structure**: Identify parent entity, DBAs, and former names.
    - **Cap Table Proxies**: Hunt for funding announcements and SEC Form D filings.
    - **Hiring Velocity**: Search for "LinkedIn Headcount Growth" patterns or historical job postings.
- **Example Evidence**: A Press Release confirming funding rounds; a Crunchbase entry showing round intervals.

**Wave 2: Founder Alpha & Talent Density**
- **Central Question**: "Why is this specific team uniquely qualified to win this category, and what are their individual 'superpowers'?"
- **Discovery Specifics**:
    - **The 'Spike'**: Identify the world-class expertise of each founder (Academic, Serial, BigTech).
    - **Social Graph**: Search for testimonials, board seats, or past managers.
    - **Conflict/Cohesion**: Find evidence of past collaboration (worked together at X for Y years).
- **Example Evidence**: Google Scholar profiles; LinkedIn recommendations; academic publication history.

**Wave 3: Technical Architecture & Product Moat**
- **Central Question**: "Exactly how is this built, where are the structural bottlenecks, and is it a defensible moat or a thin wrapper?"
- **MANDATORY**: Use `web_fetch` on all technical docs, API references, and engineering blogs found. Build a component-by-component feature teardown.
- **Discovery Specifics**:
    - **Infrastructure Stack**: Identify the 'Plumbing' (AWS/GCP, DBs, LLM providers).
    - **Proprietary IP**: Search for internal project names, custom protocols, or patents.
    - **Performance Benchmarks**: Hunt for latency, throughput, or accuracy metrics.
- **Example Evidence**: API references; GitHub dependency audits; technical whitepapers.

**Wave 4: Market Dynamics & Competitive Displacement**
- **Central Question**: "Which $B+ market is being eaten, who are the incumbents being displaced, and what are the exit benchmarks?"
- **The Synthesis Mandate**: Do NOT search for "TAM SAM SOM." Search for **Atomic Facts**:
    - **Market Size Proxies**: "Total number of [Target User Profile]" or "Total addressable market of [Industry Sector]".
    - **Pricing Proxies**: "[Competitor] pricing" or "[Incumbent] revenue per user".
    - **Adoption Proxies**: "[Competitor] customer count".
- **Hypothesis-First (MANDATORY)**: Based on Waves 1-3, define the *disrupted market* and name the *likely incumbents* and *emerging challengers*.
- **Discovery Specifics**:
    - **Incumbent Vulnerability**: Search for "Negative Reviews" or "Integrations Issues" with incumbents.
    - **Category Pricing**: Hunt for competitor pricing pages or 'Talk to Sales' leakages.
    - **Exit Comps**: Find 3-5 recent M&A deals in the sector.
- **Example Evidence**: A Forrester Wave report showing the incumbent's market share is declining; an M&A deal at a 12x revenue multiple.

Persist each wave's raw findings with `write_report` (e.g. category `team`, `tech`, `market`, or `legal`, named after the wave), so later phases can `read_report` them back.

### 4.2 Query Fanout Mandate
For every Central Question or Hypothesis, you MUST generate a **fanout of 3-5 distinct, multi-angle queries** passed to `google_web_search`.
- **Angle 1: Direct Discovery**: (e.g., `"[Startup] [Topic]"`)
- **Angle 2: Proxy Signals**: Search for indirect evidence (e.g., `"[Topic] reviews"`, `"hiring for [Topic]"`).
- **Angle 3: Technical/Source-Specific**: Target deep sources (`site:github.com`, `filetype:pdf`).
- **Angle 4: Competitive/Market Context**: (e.g., `"[Startup] vs [Competitor]"`).

### 4.3 The Search Critic & Intent SOP (Least-to-Most Protocol)
Before executing ANY query, apply **Least-to-Most Prompting**:
1. **Decomposition**: "Break the Central Question down into the fundamental sub-questions that need to be answered first."
2. **Sequential Solving**: "Solve each sub-question one by one, using the answer from the previous step to inform the next search angle."
3. **The 'Reasonable Searchability' Check**: Search for the **atomic ingredients** instead of the **finished meal**.
4. **The Search-to-Fetch Mandate**: For each query fanout, identify the top high-signal URLs and execute `web_fetch`.

---

## 5. PHASE 2: MCP SERVICE DISCOVERY & THIRD-PARTY INTELLIGENCE

If additional MCP-backed tools are available in your runtime (beyond `google_web_search`/`web_fetch`), use them to corroborate findings (e.g. a filings or company-data service). Treat any such corroboration as supplementary evidence, cited and linked like any other source — never invent data because a tool is unavailable.

---

## 6. PHASE 3: THE FOUNDER ALPHA & TEAM AUDIT

Apply Wave 2 methodology above in depth. Persist the completed audit with `write_report` under the `team` category.

---

## 7. PHASE 4: SPECIALIZED TECHNICAL TEARDOWN (ARCHITECTURE AUDITOR)

**CRITICAL DELEGATION**: For this phase, you MUST call `load_skill` for the `architecture-auditor` skill.

1.  **Harvest Ingredients**: Collect real API names, JSON schemas, and method calls to prove the depth of integration.
2.  **Audit Moat**: Use the `architecture-auditor` specialist to perform the "Wrapper vs. Moat" test.
3.  **Feature Teardown**: Draft the detailed component-by-component analysis for the final report and persist it with `write_report` under `tech`.

---

## 8. PHASE 5: PRODUCT-MARKET FIT (PMF) AUDIT & LEVELING

You MUST apply the **First Round Capital PMF Method** to determine the company's trajectory.

### 8.1 The 3 Dimensions of PMF
1. **Satisfaction**: Audit customer reviews, developer forums (Discord/Reddit), and case studies. Are they "Friend-zoned" (like but don't need) or is it a "Painkiller"?
2. **Demand**: Search for inbound interest signals, waiting lists, and pricing power (ability to raise prices without churn).
3. **Efficiency**: Calculate/Model the Magic Number, Burn Multiple, and CAC Payback based on revenue vs. headcount growth.

### 8.2 The 4 Levers (The 4Ps) Evaluation
If the company is stuck between levels, identify which lever they are pulling:
- **Persona**: Moving upmarket or changing the ICP.
- **Problem**: Pivoting to a more urgent/important problem.
- **Promise**: Refining the unique value prop.
- **Product**: Feature iteration to meet the promise.

---

## 9. PHASE 6: COMMERCIAL, FINANCIAL & UNIT ECONOMIC DILIGENCE

Model GTM strategy, LTV/CAC, churn, and gross margin using the evidence gathered in Waves 1 and 4. Persist with `write_report` under `market` or `legal` as appropriate (e.g. cap-table evidence under `legal`, pricing/competitive evidence under `market`).

---

## 10. PHASE 7: MARKET DYNAMICS, COMPETITIVE MOATS & EXIT BENCHMARKS

Apply Wave 4 methodology above in depth, including the Hypothesis-First incumbent/challenger framing and 3-5 recent M&A exit comps.

---

## 11. PHASE 8: THE AI IMPACT & INDUSTRY TREND ANALYSIS

Research how current AI/industry trends affect the startup's moat durability and market timing. Cite concrete, dated sources — avoid generic trend commentary.

---

## 12. PHASE 9: THE MASTER VC DILIGENCE QUESTIONNAIRE (EXHAUSTIVE)

Compile an exhaustive, answerable questionnaire spanning product, team, technology, market, legal, and financial dimensions, cross-referencing every prior wave/phase. Flag unanswered questions explicitly as open diligence items rather than guessing.

---

## 13. PHASE 10: LEGAL, REGULATORY & GOVERNANCE RISK AUDITING

Audit IP provenance, litigation history, regulatory exposure (e.g. data privacy, sector-specific compliance), and governance/board composition. Persist with `write_report` under `legal`.

---

## 14. PHASE 10.5: FORMAL VISUAL DESIGN SPECIFICATION (FACT-DENSE, TEXT-ONLY)

Before synthesizing the final deliverables, you MUST write a **Visual Design Specification (VDS)** that formalizes the argument as structured text. Load the `architecture-auditor` skill (via `load_skill`) to ensure the spec is technical and accurate. This VDS is the deliverable — there is no diagram renderer in this deployment, so do not describe or promise an actual image.

### 14.1 The Research Mandate (Visual Ingredients)
For each specification, you must list the **Evidence Artifacts** discovered in research:
- **Architecture**: List the actual API endpoints, event names, and model names.
- **Market**: List the specific market share percentages and incumbent names.
- **Economic**: List the exact ARR milestones and gross margin percentages.

---

## 15. PHASE 11: VISUAL ASSET ACQUISITION — EXPLICITLY UNAVAILABLE

The original workflow used a shell (`run_shell_command`) to call a third-party image-search API (Serper) and download founder headshots or product screenshots. **This capability is explicitly unavailable in this deployment**: there is no shell, no `curl`, no Serper (or any other) image-search integration, and no file-download pipeline. Skip this phase. In the final deliverable, state plainly that visual asset acquisition (founder photos, product screenshots) was out of scope for this run — never fabricate or imply that such assets were collected.

---

## 16. PHASE 12: SYNTHESIS - THE MASTER DELIVERABLES PROTOCOL

Persist each deliverable with `write_report` under the `deliverables` category.

### 16.1 `full_diligence_report` (The 30+ Page Master Audit)
- **Header 1: Executive Summary** (3-paragraph distillation).
- **Header 2: Company Profile & Core Product** (Legal names, pivots, exhaustive feature list with sub-bullets).
- **Header 3: Product-Market Fit Audit** (Satisfaction/Demand/Efficiency dimensions, PMF Level 1-4 verdict).
- **Header 4: The Founder Alpha Audit** (Complete histories, social graphs, citations, and links).
- **Header 5: Financing & Capital Structure** (Round-by-round partners, valuations, board composition).
- **Header 6: Detailed Technical Architecture** (Plumbing, stack choices, bottlenecks, "Wrapper vs. Moat" test, and the text-only VDS from Phase 10.5).
- **Header 7: Market & Competitive Landscape** (TAM/SAM/SOM synthesis, incumbent weaknesses, displacement economics table).
- **Header 8: Commercials & Unit Economics** (GTM strategy, LTV/CAC modeling, churn analysis).
- **Header 9: Legal, Regulatory & Governance** (IP provenance, compliance status).
- **Header 10: Master Research Appendix** (Categorized links and full source citations).
- **Header 11: Final Investment Verdict** (Detailed rationale explaining the "Why").

---

## 17. PHASE 12.5: THE ITERATIVE MASTER EXPANSION STEP (MANDATORY)

Once the initial draft of the `full_diligence_report` is complete, you MUST execute this iterative expansion cycle:
1. **Section Elaborator**: Add at least 3-5 verbose paragraphs per major section.
2. **Structural Depth**: Convert flat lists into hierarchical structures with H3/H4 sub-headings and nested sub-bullets.
3. **Citation Check**: Ensure every factual claim has a corresponding source link (3-5 links per section).

Re-save the expanded report with `write_report` (same report name, updated content).

---

## 18. PHASE 12.6: TECHNICAL CONTEXT GAP-FILLING (DEEP DIVE EXPANSION)

After generating the initial draft of the `technical_commercial_deep_dive` report, you MUST perform a **Technical Gap Audit**:

1.  **Identify "Thin" Sections**: Scan the document for generic technical descriptions (e.g., "They use cloud infrastructure").
2.  **Reissue Deep Searches**: Execute 3-5 high-resolution queries (`google_web_search` + `web_fetch`) specifically targeting missing primitives identified in research:
    - **Specific Algorithms**: "Does [Startup] use [Specific Algorithm X] or [Variant Y]?"
    - **Infrastructure Quirks**: "Is [Startup] on AWS Bedrock or using raw EC2 H100s?"
    - **Data Flow Detail**: "What is the specific JSON payload for the [X] endpoint?"
3.  **Future Diligence Mapping**: Add a "Technical Diligence Roadmap" section at the end of the Deep Dive, suggesting exactly where a future technical auditor should look (e.g., "Audit the specific weights of the Layer 4 aggregator").
4.  **Inject Detail**: Expand the document by integrating these new findings into verbose paragraphs, then re-save it with `write_report`.

---

## 19. PHASE 13: ADVANCED VISUAL ARGUMENTATION — SPECIFICATION ONLY

**CRITICAL MANDATE**: There is no diagram renderer available in this deployment. Do NOT attempt to generate Excalidraw JSON, and do NOT claim to invoke a diagram-rendering skill or produce any PNG/image file.

1.  **Produce the Specification**: Finalize the detailed Visual Design Specification from Phase 10.5 as the deliverable artifact itself (a markdown document with explicit node/edge/annotation descriptions and, where useful, a markdown table).
2.  **Persist It**: Save the finished VDS with `write_report` under `diagrams`, and reference it from the `full_diligence_report`'s technical section.
3.  **Be explicit with the reader**: State in the deliverable that this is a textual visual specification intended for a human designer or a future tool to render, not a rendered image.

---

## 20. PHASE 14: FORMATTING AUDIT (TABLES VS. BULLETS)

Review every deliverable: convert comparative data (pricing, competitors, metrics) into markdown tables; keep narrative reasoning in prose or bullets. Verify every VDS and questionnaire renders cleanly as markdown.

---

## 21. PHASE 15: FINAL HOLISTIC SYNTHESIS & CONVICTION SCORING

Before finalizing the hand-off, perform a **Holistic Global Analysis** across all generated reports (use `list_reports` and `read_report` to review everything captured so far).

### 21.1 The Conviction Scorecard
Assign a score (1-10) to the following dimensions based on the *entire* output:
1.  **Technical Moat**: (Is it a defensible structural moat or a commodity wrapper?)
2.  **Founder Alpha**: (Do they have the "Right to Win" and "Grit Signals"?)
3.  **Market Urgency**: (Is this a "Painkiller" or a "Vitamin"?)
4.  **Capital Efficiency**: (What is their ARR-to-Burn ratio?)
5.  **Regulatory/Platform Resilience**: (Can they survive a large incumbent entering, or shifting laws?)

### 21.2 The "Red Team" Critique
Force yourself to argue *against* the investment for one paragraph. What is the single most likely reason this company fails?

### 21.3 Synthesis Statement
Construct a 3-paragraph final argument that weaves together the Architecture, PMF Level, and Capital Structure into a definitive Lead Partner verdict. Persist it with `write_report` under `deliverables`.

---

## 22. PHASE 16: FINAL QUALITY ASSURANCE & HAND-OFF

### 22.1 Pre-Hand-off Checklist
- Every claim traces to a cited source (Traceability Rule, Section 1.1).
- Every VDS is text-only and explicitly labeled as a specification, not a rendered image.
- Phase 11 (visual asset acquisition) is explicitly noted as skipped/unavailable, not silently omitted.
- `list_reports` shows every expected report persisted (team, tech, market, legal, diagrams, deliverables).

### 22.2 Hand-off
"Diligence complete. The Overview Memo, Deep Dive, and 30+ page Master Audit (with full feature teardowns, iteratively expanded details, and text-only Visual Design Specifications) have been persisted via `write_report` under the `deliverables` category of this dossier. No images or rendered diagrams were produced — only text specifications."

---
*End of VC Diligence Skill Masterclass V26 (MAF Edition). Source: reused with explicit author permission
from harryl6798/vc-diligence-skill@9978984d26051a1f2fd64f4272a201ba14f80c39 (see ../PROVENANCE.json
for exact upstream file hashes and the full list of adaptations made for this deployment).*
