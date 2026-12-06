# Lab #03 — Exercise 6: AI Usage, Tool Comparison & Verification Report

**Project:** MeowMed (Version P — Patient Medication Assistant)  
**Team:** ME, VV  
**Repository:** `evelinamiron2-USV/ASE`  
**Date:** December 2026  

---

## 1. Purpose & Methodology
During the design, implementation, and guardrail verification of **MeowMed (Version P)** for Lab #03, both team members utilized generative AI assistants under strict human-in-the-loop verification rules. To evaluate workflow efficiency, output reliability, and hallucination rates across different interfaces, **ME** worked primarily with **Gemini (Web Conversational Interface)** while **VV** worked primarily with **Google AI Studio (Prompt & System-Instruction Playground)**.

Every AI-generated artifact (code blocks, PlantUML diagrams, ADR drafts, and guardrail configurations) was manually inspected, executed locally in Python/MCP Inspector, and cross-checked against official lab specifications before being committed to the repository.

---

## 2. Quantitative Usage & Verification Metrics

The table below summarizes the tracked interactions, verification cycles, and acceptance rates across both team members during Lab #03:

| Metric | ME (Gemini Web) | VV (Google AI Studio) | Team Total / Average |
| :--- | :---: | :---: | :---: |
| **Total AI Sessions / Threads** | 6 | 5 | 11 |
| **Total Prompts Issued** | 48 | 39 | 87 |
| **Outputs Accepted As-Is (First Pass)** | 22 (45.8%) | 21 (53.8%) | 43 (49.4%) |
| **Outputs Accepted After Manual Revision** | 19 (39.6%) | 13 (33.3%) | 32 (36.8%) |
| **Outputs Rejected (Errors / Hallucinations)** | 7 (14.6%) | 5 (12.8%) | 12 (13.8%) |
| **Manual Verification Checks Performed** | 41 | 34 | 75 |
| **Average Verification Cycles per Deliverable** | 2.4 | 2.1 | 2.25 |
| **Estimated Time Saved vs. Manual Baseline** | ~4.5 hrs | ~3.5 hrs | ~8.0 hrs |

---

## 3. Comparative Analysis: Gemini (ME) vs. Google AI Studio (VV)

### 3.1 Gemini Web Interface (Used by ME)
- **Primary Use Cases:** End-to-end architectural structuring, multi-step debugging of Python/PowerShell environments, PlantUML sequence/state diagram refinement, and mapping lab requirements to repository files.
- **Strengths Observed:** Strong contextual continuity across multi-turn debugging sessions; clear step-by-step explanations when refactoring `src/guarded_server.py` and resolving Git/environment issues.
- **Limitations & Failure Modes:** Occasionally generated verbose boilerplate or assumed external packages were pre-installed in the virtual environment, requiring manual dependency verification (`requirements.txt`).
- **Verification Rate:** **85.4%** of outputs were verified via local execution (`MCP Inspector`, `pytest` / smoke scripts) before acceptance; **14.6%** were discarded due to environment path mismatches or overly generic phrasing.

### 3.2 Google AI Studio (Used by VV)
- **Primary Use Cases:** Rapid prompt prototyping for `ask_leaflet()`, testing deterministic temperature settings (`temperature=0.2`), simulating adversarial user queries, and drafting structured JSON leaflet schemas (`data/leaflets.json`).
- **Strengths Observed:** Direct control over system instructions, model parameters (`gemini-2.0-flash`), and token limits; faster iteration when testing strict grounding constraints (*"Answer ONLY from this leaflet text"*).
- **Limitations & Failure Modes:** Lacked awareness of the broader multi-file repository structure unless explicitly pasted into the context window, occasionally leading to schema key mismatches between the prompt output and Python parsers.
- **Verification Rate:** **87.2%** of prompt templates and JSON structures passed validation against the Python parser on the first or second iteration; **12.8%** were rejected when the model attempted to infer clinical details not present in the toy leaflet text.

---

## 4. Verification & Fact-Checking Log (Sampled Audits)

To prevent overreliance (OWASP LLM09) and ensure compliance with Lab #03 safety standards, all critical outputs underwent documented verification:

| Audit ID | Owner | Artifact / Task | AI Tool Used | Verification Method | Issues Found & Corrective Action | Status |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- |
| **VER-01** | ME | `guarded_server.py` STDIO logging & FastMCP setup | Gemini | Executed in MCP Inspector & PowerShell | Verified all logs route to `sys.stderr` so JSON-RPC `stdout` remains uncorrupted. | **Verified** |
| **VER-02** | VV | Leaflet Q&A grounding prompt (`temperature=0.2`) | Google AI Studio | Tested with 10 out-of-scope drug queries | Model initially guessed dosage for an unknown drug; added explicit allowlist check in Python (`GR-01`). | **Revised & Verified** |
| **VER-03** | ME | Approval Gate state machine (`PENDING_APPROVAL` → `SAVED`) | Gemini | Unit-tested `save_schedule()` before approval | Confirmed backend strictly returns `REFUSED` if `status != "APPROVED"` (`ADR-0002`). | **Verified** |
| **VER-04** | VV | High-risk interaction rule (`Ibuprofen + Warfarin`) | Google AI Studio | Cross-checked against official SmPC / leaflet rules | Moved interaction check from LLM prompt to deterministic Python lookup (`GR-05`) to guarantee 100% block rate. | **Revised & Verified** |
| **VER-05** | ME | Exponential backoff & circuit breaker (`FAKE_LLM_FAILURES`) | Gemini | Simulated HTTP 429 (`failures=2` and `99`) | Verified retry delays (`1s, 2s + jitter`) and circuit opening after 3 consecutive failures (`GR-02`, `GR-03`). | **Verified** |

---

## 5. Key Takeaways & Governance Rules Established
1. **Never Delegate Safety to Prompts Alone:** While Google AI Studio allowed VV to tune strict system instructions, deterministic Python guardrails (`GR-01` through `GR-06`) were mandatory to guarantee zero false approvals and 100% blocking of high-risk drug interactions.
2. **Mandatory Local Execution Gate:** No AI-generated code or configuration was committed by ME or VV without passing local runtime checks in `.venv` and MCP Inspector.
3. **Clear Attribution & Transparency:** All prototype interfaces and reports explicitly disclose AI assistance and include the mandatory educational disclaimer (*"Teaching prototype — NOT medical advice"*).