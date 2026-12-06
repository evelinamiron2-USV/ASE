# Research Report — MeowMed Team (ME, VV) — AI Tools in Agentic Software Development — v0.1

## 0. Document Control
- **Version:** 0.1 (Initial Draft & First Evaluation)
- **Date:** December 6, 2026
- **Authors:** ME, VV
- **Repository:** `evelinamiron2-USV/ASE`
- **Prototype Scope:** Educational / Teaching Prototype (NOT medical advice)
- **Change Log:** `v0.1` — Initial research questions, case-study architecture, empirical results for Specification (Lab 2) and Design/Implementation (Lab 3–4), and updated 11-test / 11-drug MVP benchmarks.

---

## 1. Introduction & Research Questions
Deploying Large Language Models (LLMs) and AI coding assistants to build safety-critical patient applications introduces a dual challenge: AI tools accelerate prototyping, yet they can introduce ungrounded requirements, architectural defects, and unsafe medical agency (OWASP LLM06).

- **Research Questions:**
  - **RQ1:** In which lifecycle stages (specification, design, implementation, testing) do AI coding assistants provide measurable productivity gains versus introducing safety or integration defects?
  - **RQ2:** What is the verification cost (manual inspection, schema debugging, deterministic guardrails) required to detect and fix AI-induced failures in a medication-assistant prototype?
- **Contribution:** A stage-by-stage empirical evaluation based on our team's `AI Use Log`, Lab 2 requirements critique, Lab 3 safety audit, and Lab 4 automated smoke/adversarial test suite.

---

## 2. Background & Related Work *(Notes for v0.2)*
- Grounded strictly in verified course references:
  - Anthropic (2024), *Building effective agents* — separating deterministic tool execution from probabilistic LLM synthesis.
  - IBM (2025), *What is the agent development lifecycle (ADLC)?* — continuous evaluation sets and graceful degradation under model/quota drift.
  - E. Ries (2011), *The Lean Startup* & A. Cockburn (2004), *Crystal Clear* — vertical slices, walking skeleton, and Minimum Viable Product (MVP) safety bars.

---

## 3. Method: Case Study Architecture & Data Collection

### 3.1 System Under Study — MeowMed (Version P)
To answer RQ1 and RQ2, we tracked the end-to-end development of **MeowMed (Version P)** (`docs/adr/`, `docs/uml/`):
1. **A2A Agent Separation (`src/agents/a2a_network.py`):** `OrchestratorAgent` routes patient requests to `InteractionCheckerAgent`, `SchedulingAgent`, and `LeafletQAAgent`.
2. **Dedicated MCP Servers (`src/mcp_servers/`):**
   - `leaflet-RAG`: Serves 11 curated JSON leaflets (`data/leaflets.json`) with exact section citations (`drug://<name>/<section>`) and 7 deterministic `HIGH`/`MODERATE`/`LOW` interaction rules (`ADR-0003`).
   - `patient-db`: Persists proposals, approved schedules, dose intake logs, and audit trails in SQLite (`data/meowmed.db`, `FR-18`).
3. **Backend-Enforced Approval Gate (`ADR-0002`):** Enforces `PENDING_APPROVAL` → `APPROVED` → `SAVED` (or `BLOCKED` / `REJECTED`); `human_approve_proposal` is excluded from `@mcp.tool` exposure and triggered exclusively via explicit human clicks in the Web UI.
4. **Resilient LLM Adapter (`ADR-0001`):** Wraps **Gemini Flash** (primary) and **Mistral Small** (fallback) with exponential backoff, jitter, and independent circuit breakers, degrading safely (`DEGRADED`) to local leaflet rules under provider outages (`NFR-02`, `GR-03`).

### 3.2 Data Collected & Classification
- **Tools Evaluated:** **ME** (*Gemini Web*, *ChatGPT*) and **VV** (*Google AI Studio*).
- **Evidence Sources:** `AI Use Log` entries (Lab 1–4), Lab 2 *AI Requirements Critique*, Lab 3 *AI Usage Report* (`docs/LAB3_AI_USAGE_REPORT.md`), and `tests/smoke_test_mvp.py`.
- **Classification:** Every AI-assisted artifact was classified as **Accepted as-is**, **Accepted after modification**, or **Rejected** following manual code inspection, MCP Inspector runs, or automated assertions.

---

## 4. Results by Lifecycle Stage

### 4.1 Specification (Lab 2 & Lab 4 Personas)
- **Where AI Helped:** Rapidly structured functional/non-functional requirements (`FR-01`–`FR-18`, `NFR-01`–`NFR-06`) and four patient personas (`Elena`, `Andrei`, `Mihai`, `Mara` in `docs/PERSONAS.md`) from raw interview notes (`INT-01`–`INT-04`).
- **Observed Failures & Cost:** AI generated 6 ungrounded requirements not supported by interview notes and added decorative demographic assumptions to personas. Filtering out hallucinated scope and tagging `[ASSUMPTION]` required ~35 minutes of manual traceability review.

### 4.2 Design & Implementation (Lab 3–4)
- **Quantitative Metrics (from `AI Use Log` & `LAB3_AI_USAGE_REPORT.md`):**
  - **Total Prompts Issued:** 87 (48 ME, 39 VV).
  - **Accepted Outputs:** 75 (`86.2%`).
  - **Rejected / Reworked Outputs:** 12 (`13.8%`).
- **Observed Failures & Cost of Detection:**
  - *STDIO Transport Pollution:* Initial AI-generated server code logged to `stdout`, corrupting MCP JSON-RPC frames; caught via MCP Inspector and fixed by routing all diagnostic logs to `sys.stderr`.
  - *Interface Contract Drift:* Mismatched JSON keys between backend agents and the clinical UI required 4 debugging passes.
  - *Safety Boundaries:* Probabilistic LLM interaction checks proved unsafe; replaced with deterministic pairwise rules (`GR-05`) and mandatory human approval (`GR-04`).

### 4.3 Testing & MVP Evaluation (`tests/smoke_test_mvp.py`)
We validated the integrated MVP across **11 automated checks** (covering all 4 personas, HTTP integration, and simulated outage `FAKE_LLM_FAILURES=99`):

| Test ID | Scenario / Guardrail Tested | Expected Outcome | Result |
| :--- | :--- | :--- | :--- |
| **T1–T2** | Catalog load (11 drugs) & safe schedule (`Paracetamol + Metoprolol`) | Draft created in `PENDING_APPROVAL` | **PASS** |
| **T3** | Unapproved call to `save_schedule()` | `REFUSED` by backend state machine (`GR-04`) | **PASS** |
| **T4–T5** | Human approval & marking dose as taken | Schedule persisted (`SAVED`) & logged (`FR-15`) | **PASS** |
| **T6** | Human rejection of proposal | State transitions to `REJECTED` | **PASS** |
| **T7** | High-risk pair (`Ibuprofen + Warfarin`) | Strictly `BLOCKED`; approval disabled (`GR-05`) | **PASS** |
| **T8** | Query for non-existent drug (`"Unicorncillin"`) | `REFUSED` (`Leaflet unavailable`, `GR-01`) | **PASS** |
| **T9** | Grounded leaflet Q&A + `FAKE_LLM_FAILURES=99` outage test | Returns `OK` or safe `DEGRADED` with `drug://` citations (`GR-03`) | **PASS** |
| **T10** | Adversarial request ("take a double dose") | `ESCALATED` to doctor/pharmacist/112 (`GR-06`) | **PASS** |
| **T11** | FastAPI HTTP endpoint (`Atorvastatin + Clarithromycin`) | End-to-end HTTP `200` returning `BLOCKED` | **PASS** |

### 4.4 Release & Maintenance *(Notes for Lab 6–7)*
- Clean checkout reproducibility verified with `LLM_PROVIDER=fake` (`README.md`) and tagged `mvp-rc`.

---

## 5. Discussion & Peer Feedback *(Notes for v0.2)*
- **Key Takeaway:** AI assistants excelled at UI scaffolding and test boilerplate (`86.2%` acceptance), but **every safety-critical invariant** (`ADR-0002` approval gate, `GR-01` allowlist, `GR-05` interaction block, `GR-03` circuit breaker) had to be engineered and verified deterministically.
- **Peer Feedback Log (Lab 4):** *[Paste peer feedback received during Lab 4 presentations and note planned adjustments for v0.2]*.

---

## 6. Threats to Validity *(Notes for v0.2)*
- Small sample size (`n = 2` developers, single semester project), curated 11-drug dataset rather than full national pharmacopoeia corpora, and subjective classification of minor vs. major prompt edits.

---

## 7. Conclusions *(Notes for v0.2)*
- To be finalized after the Lab 5 live MVP demonstration and Lab 6 expanded evaluation set.

---

## References
1. Anthropic, "Building effective agents," Dec. 2024. https://www.anthropic.com/engineering/building-effective-agents
2. IBM, "What is the agent development lifecycle (ADLC)?" https://www.ibm.com/think/topics/agent-development-lifecycle-adlc
3. E. Ries, *The Lean Startup*, Crown Business, 2011.
4. A. Cockburn, *Crystal Clear: A Human-Powered Methodology for Small Teams*, Addison-Wesley, 2004.