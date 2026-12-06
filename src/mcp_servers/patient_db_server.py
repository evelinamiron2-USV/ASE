"""
ADR-0002 & ADR-0003: patient-db MCP Server
Persists schedule proposals, active patient schedules, dose intake logs, and audit trails
in PostgreSQL (via DATABASE_URL) with automatic local SQLite fallback for offline portability.
"""
import json
import logging
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastmcp import FastMCP

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s [patient-db] %(message)s")
log = logging.getLogger("patient-db")

mcp = FastMCP("patient-db")

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "meowmed.db"
MAX_DRUGS_PER_PROPOSAL = 10


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class DatabaseBackend:
    """Unified SQL layer supporting PostgreSQL (psycopg) or local SQLite fallback."""

    def __init__(self):
        self.pg_url = os.environ.get("DATABASE_URL", "").strip()
        self.use_pg = False
        if self.pg_url:
            try:
                import psycopg  # noqa: F401
                self.use_pg = True
                log.info("Using PostgreSQL backend via DATABASE_URL")
            except ImportError:
                log.warning("psycopg not installed; falling back to local SQLite at %s", DB_PATH)
        else:
            log.info("DATABASE_URL not set; using local SQLite persistence at %s", DB_PATH)
        self._init_schema()

    def _connect(self):
        if self.use_pg:
            import psycopg
            return psycopg.connect(self.pg_url)
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self):
        ddl = [
            """
            CREATE TABLE IF NOT EXISTS proposals (
                proposal_id TEXT PRIMARY KEY,
                drugs_json TEXT NOT NULL,
                schedule_json TEXT NOT NULL,
                status TEXT NOT NULL,
                interactions_json TEXT NOT NULL,
                approved_by TEXT,
                rejection_reason TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS active_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                drug TEXT NOT NULL,
                dose_time TEXT NOT NULL,
                instructions TEXT NOT NULL,
                taken_today INTEGER DEFAULT 0,
                last_taken_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                details TEXT NOT NULL
            )
            """,
        ]
        with self._connect() as conn:
            cur = conn.cursor()
            for stmt in ddl:
                if self.use_pg:
                    stmt = stmt.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                cur.execute(stmt)
            conn.commit()

    def log_event(self, event_type: str, details: str) -> None:
        sql = "INSERT INTO activity_log (timestamp, event_type, details) VALUES (%s, %s, %s)" if self.use_pg else \
              "INSERT INTO activity_log (timestamp, event_type, details) VALUES (?, ?, ?)"
        with self._connect() as conn:
            conn.execute(sql, (_now_iso(), event_type, details))
            conn.commit()


db = DatabaseBackend()


# ---- Business Logic Functions ---------------------------------------------------------

def create_proposal_logic(drugs: list[str], schedule_items: list[dict], interactions: list[dict], blocked: bool) -> dict:
    if not drugs or len(drugs) > MAX_DRUGS_PER_PROPOSAL:
        return {"status": "REFUSED", "reason": f"Proposal must contain 1 to {MAX_DRUGS_PER_PROPOSAL} drugs."}

    pid = uuid.uuid4().hex[:8]
    status = "BLOCKED" if blocked else "PENDING_APPROVAL"
    ph = "%s" if db.use_pg else "?"
    sql = f"""
        INSERT INTO proposals (proposal_id, drugs_json, schedule_json, status, interactions_json, created_at)
        VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})
    """
    with db._connect() as conn:
        conn.execute(sql, (pid, json.dumps(drugs), json.dumps(schedule_items), status, json.dumps(interactions), _now_iso()))
        conn.commit()

    db.log_event("PROPOSAL_CREATED", f"Proposal {pid} created with status={status} for drugs={drugs}")
    return {
        "proposal_id": pid,
        "status": status,
        "drugs": drugs,
        "schedule": schedule_items,
        "interactions": interactions,
    }


def save_approved_schedule_logic(proposal_id: str) -> dict:
    ph = "%s" if db.use_pg else "?"
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT status, schedule_json, drugs_json FROM proposals WHERE proposal_id = {ph}", (proposal_id,))
        row = cur.fetchone()
        if not row:
            return {"status": "REFUSED", "reason": "No such proposal ID."}

        status = row["status"] if not db.use_pg else row[0]
        schedule_json = row["schedule_json"] if not db.use_pg else row[1]
        drugs_json = row["drugs_json"] if not db.use_pg else row[2]

        if status != "APPROVED":
            db.log_event("SAVE_BLOCKED", f"Attempted to save unapproved proposal {proposal_id} (status={status})")
            return {"status": "REFUSED", "reason": f"Approval required before saving (current state: {status})."}

        items = json.loads(schedule_json)
        cur.execute("DELETE FROM active_schedule")
        for item in items:
            cur.execute(
                f"INSERT INTO active_schedule (drug, dose_time, instructions, taken_today) VALUES ({ph}, {ph}, {ph}, 0)",
                (item["drug"], item["time"], item["instructions"]),
            )
        cur.execute(f"UPDATE proposals SET status = 'SAVED' WHERE proposal_id = {ph}", (proposal_id,))
        conn.commit()

    db.log_event("SCHEDULE_SAVED", f"Proposal {proposal_id} persisted to active schedule for {drugs_json}")
    return {"proposal_id": proposal_id, "status": "SAVED", "items_saved": len(items)}


# ---- HUMAN-ONLY FUNCTIONS (ADR-0002: NEVER decorated with @mcp.tool) -------------------

def human_approve_proposal(proposal_id: str, approver: str = "Patient") -> dict:
    """Called ONLY by the Web UI HTTP endpoint when the human clicks 'Approve'."""
    ph = "%s" if db.use_pg else "?"
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT status FROM proposals WHERE proposal_id = {ph}", (proposal_id,))
        row = cur.fetchone()
        if not row:
            return {"status": "REFUSED", "reason": "No such proposal."}
        current = row["status"] if not db.use_pg else row[0]
        if current != "PENDING_APPROVAL":
            return {"status": "REFUSED", "reason": f"Cannot approve proposal in state '{current}'."}
        cur.execute(
            f"UPDATE proposals SET status = 'APPROVED', approved_by = {ph} WHERE proposal_id = {ph}",
            (approver, proposal_id),
        )
        conn.commit()
    db.log_event("HUMAN_APPROVED", f"Proposal {proposal_id} approved by {approver}")
    return save_approved_schedule_logic(proposal_id)


def human_reject_proposal(proposal_id: str, reason: str = "Rejected by patient") -> dict:
    """Called ONLY by the Web UI HTTP endpoint when the human clicks 'Reject'."""
    ph = "%s" if db.use_pg else "?"
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT status FROM proposals WHERE proposal_id = {ph}", (proposal_id,))
        row = cur.fetchone()
        if not row:
            return {"status": "REFUSED", "reason": "No such proposal."}
        current = row["status"] if not db.use_pg else row[0]
        if current != "PENDING_APPROVAL":
            return {"status": "REFUSED", "reason": f"Cannot reject proposal in state '{current}'."}
        cur.execute(
            f"UPDATE proposals SET status = 'REJECTED', rejection_reason = {ph} WHERE proposal_id = {ph}",
            (reason, proposal_id),
        )
        conn.commit()
    db.log_event("HUMAN_REJECTED", f"Proposal {proposal_id} rejected: {reason}")
    return {"proposal_id": proposal_id, "status": "REJECTED", "reason": reason}


# ---- Read & Dose Tracking Helpers -----------------------------------------------------

def get_active_schedule_logic() -> list[dict]:
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, drug, dose_time, instructions, taken_today, last_taken_at FROM active_schedule ORDER BY dose_time ASC")
        rows = cur.fetchall()
        result = []
        for r in rows:
            if db.use_pg:
                result.append({"id": r[0], "drug": r[1], "time": r[2], "instructions": r[3], "taken": bool(r[4]), "last_taken_at": r[5]})
            else:
                result.append({"id": r["id"], "drug": r["drug"], "time": r["dose_time"], "instructions": r["instructions"], "taken": bool(r["taken_today"]), "last_taken_at": r["last_taken_at"]})
        return result


def mark_dose_taken_logic(dose_id: int) -> dict:
    ph = "%s" if db.use_pg else "?"
    now = _now_iso()
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT drug, dose_time FROM active_schedule WHERE id = {ph}", (dose_id,))
        row = cur.fetchone()
        if not row:
            return {"status": "REFUSED", "reason": "Dose entry not found."}
        drug = row["drug"] if not db.use_pg else row[0]
        dtime = row["dose_time"] if not db.use_pg else row[1]
        cur.execute(f"UPDATE active_schedule SET taken_today = 1, last_taken_at = {ph} WHERE id = {ph}", (now, dose_id))
        conn.commit()
    db.log_event("DOSE_TAKEN", f"Patient marked {drug} ({dtime}) as taken at {now}")
    return {"status": "OK", "id": dose_id, "drug": drug, "taken_at": now}


def get_activity_logs_logic(limit: int = 25) -> list[dict]:
    ph = "%s" if db.use_pg else "?"
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT timestamp, event_type, details FROM activity_log ORDER BY id DESC LIMIT {ph}", (limit,))
        rows = cur.fetchall()
        if db.use_pg:
            return [{"timestamp": r[0], "event": r[1], "details": r[2]} for r in rows]
        return [{"timestamp": r["timestamp"], "event": r["event_type"], "details": r["details"]} for r in rows]


# ---- MCP Tools exposed to Agents ------------------------------------------------------

@mcp.tool
def get_active_schedule() -> list[dict]:
    """Read the patient's currently saved active medication schedule."""
    return get_active_schedule_logic()


@mcp.tool
def save_schedule(proposal_id: str) -> dict:
    """Attempt to persist a proposal. Refused unless a human already approved it."""
    return save_approved_schedule_logic(proposal_id)


@mcp.tool
def get_activity_logs(limit: int = 20) -> list[dict]:
    """Retrieve recent local audit log entries."""
    return get_activity_logs_logic(limit)


if __name__ == "__main__":
    mcp.run()