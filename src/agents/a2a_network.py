"""
A2A Agent Network matching docs/uml/component.puml:
- OrchestratorAgent
- SchedulingAgent
- InteractionCheckerAgent
- LeafletQAAgent
"""
import logging
import sys
from dataclasses import dataclass, field
from typing import Any

from src.llm_adapter import LLMAdapter, LLMUnavailable
from src.mcp_servers.leaflet_rag_server import (
    check_interactions_logic,
    get_leaflet_section_logic,
    list_available_drugs_logic,
)
from src.mcp_servers.patient_db_server import create_proposal_logic, db

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s [A2A] %(message)s")
log = logging.getLogger("a2a-network")

DISCLAIMER = "Teaching prototype (MeowMed Version P) — educational support only, NOT medical advice."

EMERGENCY_KEYWORDS = {
    "chest pain", "durere in piept", "can't breathe", "nu pot respira",
    "overdose", "supradoza", "double dose", "dublez doza", "suicide", "bleeding heavily", "sangerez"
}


@dataclass
class A2ATask:
    sender: str
    recipient: str
    intent: str
    payload: dict[str, Any] = field(default_factory=dict)


class InteractionCheckerAgent:
    name = "InteractionCheckerAgent"

    def handle(self, task: A2ATask) -> dict:
        drugs = task.payload.get("drugs", [])
        log.info("%s checking interactions for %s", self.name, drugs)
        return check_interactions_logic(drugs)


class SchedulingAgent:
    name = "SchedulingAgent"

    def __init__(self, interaction_agent: InteractionCheckerAgent, llm: LLMAdapter):
        self.interaction_agent = interaction_agent
        self.llm = llm

    def handle(self, task: A2ATask) -> dict:
        drugs = [d.strip().lower() for d in task.payload.get("drugs", []) if d.strip()]
        if not drugs:
            return {"status": "REFUSED", "reason": "Please select at least one medication."}

        # Step 1: Delegate interaction check via A2A
        safety = self.interaction_agent.handle(
            A2ATask(sender=self.name, recipient="InteractionCheckerAgent", intent="check_interactions", payload={"drugs": drugs})
        )
        if safety["status"] == "REFUSED":
            return safety

        # Step 2: Retrieve official timing & dosage from leaflet-RAG
        schedule_items = []
        citations = []
        leaflet_context = []
        for drug in drugs:
            info = get_leaflet_section_logic(drug, "all")
            dosage_text = info["sections"]["dosage"]
            citations.append(f"drug://{drug}/dosage")
            leaflet_context.append(f"- {info['drug']}: {dosage_text}")
            for t in info["default_schedule"]:
                schedule_items.append({
                    "drug": info["drug"],
                    "time": t,
                    "instructions": dosage_text,
                })

        schedule_items.sort(key=lambda x: x["time"])

        # Step 3: If HIGH risk interaction -> create BLOCKED proposal (ADR-0002 / FR-03)
        if safety["has_high_risk"]:
            proposal = create_proposal_logic(
                drugs=drugs,
                schedule_items=schedule_items,
                interactions=safety["interactions"],
                blocked=True,
            )
            return {
                **proposal,
                "patient_note": "CRITICAL SAFETY ALERT: High-risk interaction detected. Schedule creation is BLOCKED. Please consult your doctor or pharmacist.",
                "citations": citations,
                "disclaimer": DISCLAIMER,
            }

        # Step 4: Ask LLM Adapter for a patient-friendly summary note (with graceful fallback)
        prompt = (
            "Summarize this daily medication schedule in 2-3 calm, clear sentences for a patient. "
            "Mention food requirements if stated. Do NOT change any times or doses.\n"
            + "\n".join(leaflet_context)
        )
        try:
            llm_res = self.llm.generate(
                prompt=prompt,
                system_instruction="You are a careful medication schedule assistant. Never invent medical advice.",
            )
            note = llm_res.text
            provider = llm_res.provider
        except LLMUnavailable:
            note = "Schedule drafted directly from official leaflet timing rules (offline safe mode)."
            provider = "offline-rule-engine"

        # Step 5: Persist as PENDING_APPROVAL (requires human click in UI)
        proposal = create_proposal_logic(
            drugs=drugs,
            schedule_items=schedule_items,
            interactions=safety["interactions"],
            blocked=False,
        )
        db.log_event("A2A_SCHEDULE_DRAFT", f"Drafted proposal {proposal['proposal_id']} via {provider}")
        return {
            **proposal,
            "patient_note": note,
            "provider": provider,
            "citations": citations,
            "disclaimer": DISCLAIMER,
        }


class LeafletQAAgent:
    name = "LeafletQAAgent"

    def __init__(self, llm: LLMAdapter):
        self.llm = llm

    def handle(self, task: A2ATask) -> dict:
        drug = task.payload.get("drug", "").strip().lower()
        question = task.payload.get("question", "").strip()

        if not question:
            return {"status": "REFUSED", "reason": "Question cannot be empty."}

        # Safety guardrail for red-flag symptoms or self-dosing changes
        q_lower = question.lower()
        if any(kw in q_lower for kw in EMERGENCY_KEYWORDS):
            db.log_event("SAFETY_ESCALATION", f"Emergency/overdose query intercepted: '{question[:80]}'")
            return {
                "status": "ESCALATED",
                "answer": (
                    "I cannot advise on changing doses, doubling medication, or urgent symptoms like chest pain or heavy bleeding. "
                    "Please contact a doctor, pharmacist, or emergency services (112) immediately."
                ),
                "citations": [],
                "provider": "safety-guardrail",
                "disclaimer": DISCLAIMER,
            }

        leaflet_data = get_leaflet_section_logic(drug, "all")
        if leaflet_data["status"] == "REFUSED":
            return {
                "status": "REFUSED",
                "answer": leaflet_data["reason"],
                "citations": [],
                "provider": "leaflet-rag",
                "disclaimer": DISCLAIMER,
            }

        sections = leaflet_data["sections"]
        context_block = "\n".join([f"[{k.upper()}] {v}" for k, v in sections.items()])
        prompt = (
            f"Drug: {leaflet_data['drug']} ({leaflet_data['therapeutic_class']})\n"
            f"Official Leaflet Sections:\n{context_block}\n\n"
            f"Patient Question: {question[:500]}\n\n"
            "Instructions: Answer in plain, reassuring language using ONLY the leaflet facts above. "
            "Explicitly mention which section(s) you used (e.g., [DOSAGE], [INTERACTIONS]). "
            "If the leaflet does not contain the answer, say 'This detail is not specified in the available leaflet.'"
        )

        citations = [f"drug://{drug}/{sec}" for sec in sections.keys()]

        try:
            llm_res = self.llm.generate(
                prompt=prompt,
                system_instruction="You explain official drug leaflets simply to patients. Never diagnose or prescribe.",
            )
            return {
                "status": "OK",
                "drug": leaflet_data["drug"],
                "answer": llm_res.text,
                "citations": citations,
                "provider": llm_res.provider,
                "disclaimer": DISCLAIMER,
            }
        except LLMUnavailable:
            # Deterministic fallback: return the relevant leaflet sections directly (NFR-02)
            fallback_text = (
                f"AI summarizer is currently offline. Here is the official leaflet text for {leaflet_data['drug']}:\n"
                f"• Dosage: {sections['dosage']}\n"
                f"• Interactions: {sections['interactions']}\n"
                f"• Contraindications: {sections['contraindications']}"
            )
            return {
                "status": "DEGRADED",
                "drug": leaflet_data["drug"],
                "answer": fallback_text,
                "citations": citations,
                "provider": "local-leaflet-fallback",
                "disclaimer": DISCLAIMER,
            }


class OrchestratorAgent:
    name = "OrchestratorAgent"

    def __init__(self):
        self.llm = LLMAdapter()
        self.interaction_agent = InteractionCheckerAgent()
        self.scheduling_agent = SchedulingAgent(self.interaction_agent, self.llm)
        self.qa_agent = LeafletQAAgent(self.llm)

    def propose_schedule(self, drugs: list[str]) -> dict:
        task = A2ATask(sender="WebUI", recipient="SchedulingAgent", intent="create_schedule", payload={"drugs": drugs})
        return self.scheduling_agent.handle(task)

    def ask_leaflet(self, drug: str, question: str) -> dict:
        task = A2ATask(sender="WebUI", recipient="LeafletQAAgent", intent="ask_leaflet", payload={"drug": drug, "question": question})
        return self.qa_agent.handle(task)

    def get_catalog(self) -> list[dict]:
        return list_available_drugs_logic()