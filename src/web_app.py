"""
MeowMed (Version P) - Patient Web UI & API Server
Connects the responsive patient interface to the A2A Orchestrator and human-only Approval Gate.
"""
from pathlib import Path
from typing import List

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.agents.a2a_network import OrchestratorAgent
from src.mcp_servers.patient_db_server import (
    get_active_schedule_logic,
    get_activity_logs_logic,
    human_approve_proposal,
    human_reject_proposal,
    mark_dose_taken_logic,
)

app = FastAPI(title="MeowMed — Patient Medication Assistant (Version P)")
orchestrator = OrchestratorAgent()

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ProposeRequest(BaseModel):
    drugs: List[str]


class ApprovalRequest(BaseModel):
    proposal_id: str
    approver: str = "Patient"


class RejectRequest(BaseModel):
    proposal_id: str
    reason: str = "Rejected by patient"


class AskLeafletRequest(BaseModel):
    drug: str
    question: str


@app.get("/")
def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/catalog")
def api_catalog():
    return {"drugs": orchestrator.get_catalog()}


@app.get("/api/schedule")
def api_schedule():
    return {"items": get_active_schedule_logic()}


@app.post("/api/schedule/propose")
def api_propose(req: ProposeRequest):
    return orchestrator.propose_schedule(req.drugs)


@app.post("/api/schedule/approve")
def api_approve(req: ApprovalRequest):
    # ADR-0002: Human-only endpoint, never exposed as an MCP tool
    return human_approve_proposal(req.proposal_id, req.approver)


@app.post("/api/schedule/reject")
def api_reject(req: RejectRequest):
    return human_reject_proposal(req.proposal_id, req.reason)


@app.post("/api/schedule/take/{dose_id}")
def api_take_dose(dose_id: int):
    return mark_dose_taken_logic(dose_id)


@app.post("/api/leaflet/ask")
def api_ask_leaflet(req: AskLeafletRequest):
    return orchestrator.ask_leaflet(req.drug, req.question)


@app.get("/api/logs")
def api_logs():
    return {"logs": get_activity_logs_logic(20)}