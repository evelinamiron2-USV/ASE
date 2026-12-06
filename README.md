# 🐾 MeowMed — Patient Medication Assistant (Version P)

> **Disclaimer:** MeowMed is a university teaching prototype developed for educational and research evaluation purposes only. It does **not** provide medical advice, diagnosis, or treatment recommendations. Always consult a qualified physician or pharmacist.

**MeowMed (Version P)** is a safety-first, patient-facing medication management and leaflet assistant built using an **Agent-to-Agent (A2A)** architecture, **Model Context Protocol (MCP)** servers, and grounded **Retrieval-Augmented Generation (RAG)** over structured drug package leaflets.

---

## ✨ Key Features & Safety Guardrails

- **Multi-Agent A2A Architecture (`src/agents/a2a_network.py`):** Coordinates `OrchestratorAgent`, `SchedulingAgent`, `InteractionCheckerAgent`, and `LeafletQAAgent`.
- **Two Dedicated MCP Servers (`src/mcp_servers/`):**
  - `leaflet-RAG`: Deterministic retrieval over structured JSON leaflets (`data/leaflets.json`) with exact section citations (`drug://<name>/<section>`) and refusal of unknown drugs.
  - `patient-db`: Local SQL persistence (PostgreSQL via `DATABASE_URL` or automatic SQLite fallback) for schedules, dose intake tracking, and audit logs.
- **Backend-Enforced Approval Gate (ADR-0002):** AI agents can only draft schedules (`PENDING_APPROVAL`). Persisting an active schedule requires an explicit human approval click in the Web UI (`APPROVED` → `SAVED`).
- **High-Risk Interaction Blocking (FR-03):** Automatically detects and blocks dangerous combinations (e.g., *Ibuprofen + Warfarin*).
- **Resilient LLM Adapter (ADR-0001):** Uses **Gemini Flash** as primary provider and **Mistral Small** as fallback with exponential backoff, jitter, and circuit breakers.

---

## 📁 Repository Structure

```text
ASE/
├── data/
│   └── leaflets.json                 # Structured JSON package leaflets & interaction rules
├── docs/
│   ├── adr/                          # Architectural Decision Records (ADR-0001 to ADR-0003)
│   ├── uml/                          # PlantUML & exported diagrams (Component, Sequence, State, UseCase)
│   ├── PERSONAS.md                   # Patient personas used for Lab #04 evaluation
│   └── RESEARCH_REPORT_v0.1.md       # Lab #04 Research Report v0.1
├── src/
│   ├── agents/
│   │   └── a2a_network.py            # 4-agent A2A coordination layer
│   ├── mcp_servers/
│   │   ├── leaflet_rag_server.py     # MCP server for grounded leaflet retrieval
│   │   └── patient_db_server.py      # MCP server for schedules, approval gate & audit logs
│   ├── static/
│   │   └── index.html                # Responsive Patient Web UI
│   ├── guarded_server.py             # Lab #03 standalone guarded MCP prototype
│   ├── llm_adapter.py                # Gemini -> Mistral fallback adapter with circuit breakers
│   └── web_app.py                    # FastAPI server connecting Web UI to A2A & human endpoints
├── tests/
│   └── smoke_test_mvp.py             # Automated 10-case functional & adversarial test suite
├── .env.example                      # Environment variable template
└── requirements.txt                  # Python dependencies