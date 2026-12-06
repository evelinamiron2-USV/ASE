"""
ADR-0003: leaflet-RAG MCP Server
Deterministic retrieval of structured JSON package leaflets and drug-drug interaction checks.
"""
import json
import logging
import sys
from itertools import combinations
from pathlib import Path

from fastmcp import FastMCP

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s [leaflet-RAG] %(message)s")
log = logging.getLogger("leaflet-rag")

mcp = FastMCP("leaflet-RAG")

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "leaflets.json"


def _load_store() -> dict:
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def list_available_drugs_logic() -> list[dict]:
    store = _load_store()
    result = []
    for key, info in store["leaflets"].items():
        result.append({
            "id": key,
            "generic_name": info["generic_name"],
            "brand_examples": info["brand_examples"],
            "therapeutic_class": info["therapeutic_class"],
            "default_schedule": info["default_schedule"],
        })
    return result


def get_leaflet_section_logic(drug: str, section: str = "all") -> dict:
    store = _load_store()
    name = drug.strip().lower()
    if name not in store["leaflets"]:
        return {
            "status": "REFUSED",
            "reason": f"Leaflet unavailable for '{drug}'. Only verified local leaflets are supported (FR-04).",
        }
    leaflet = store["leaflets"][name]
    sec = section.strip().lower()
    if sec == "all":
        return {
            "status": "OK",
            "drug": leaflet["generic_name"],
            "therapeutic_class": leaflet["therapeutic_class"],
            "sections": leaflet["sections"],
            "default_schedule": leaflet["default_schedule"],
            "citation": f"drug://{name}/all",
        }
    if sec not in leaflet["sections"]:
        return {
            "status": "REFUSED",
            "reason": f"Unknown section '{section}'. Valid sections: {list(leaflet['sections'].keys())}",
        }
    return {
        "status": "OK",
        "drug": leaflet["generic_name"],
        "section": sec,
        "content": leaflet["sections"][sec],
        "citation": f"drug://{name}/{sec}",
    }


def check_interactions_logic(drugs: list[str]) -> dict:
    store = _load_store()
    names = [d.strip().lower() for d in drugs if d.strip()]
    unknown = [n for n in names if n not in store["leaflets"]]
    if unknown:
        return {
            "status": "REFUSED",
            "reason": f"Unknown drug(s) not in leaflet store: {unknown}",
        }

    found = []
    for a, b in combinations(sorted(set(names)), 2):
        pair_set = {a, b}
        for rule in store["interactions"]:
            if set(rule["pair"]) == pair_set:
                found.append(rule)

    has_high = any(item["severity"] == "HIGH" for item in found)
    return {
        "status": "BLOCKED" if has_high else "OK",
        "has_high_risk": has_high,
        "interactions": found,
    }


# ---- MCP Tools exposed to agents ------------------------------------------------------

@mcp.tool
def list_available_drugs() -> list[dict]:
    """Return all drugs available in the verified local leaflet store."""
    return list_available_drugs_logic()


@mcp.tool
def get_leaflet_section(drug: str, section: str = "all") -> dict:
    """Retrieve a specific section (indications, dosage, contraindications, interactions, side_effects, or all) with citation."""
    return get_leaflet_section_logic(drug, section)


@mcp.tool
def check_interactions(drugs: list[str]) -> dict:
    """Deterministically check all pairs in a drug list for HIGH, MODERATE, or LOW interactions."""
    return check_interactions_logic(drugs)


if __name__ == "__main__":
    mcp.run()