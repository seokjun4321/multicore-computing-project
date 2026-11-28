"""Resolve project evidence filenames recorded before the public naming update."""
from pathlib import Path


ARCHIVED_NAMES = {
    "gem5-request.json": "m2_requested.json",
    "gem5-summary.json": "m2_summary.json",
    "gem5-event-record.json": "m2_event_record.json",
    "gem5-config-check.json": "m2_config_check.json",
    "gem5-events.jsonl": "m2_events.jsonl",
    "gem5-restore.json": "m2_restored_from.json",
    "gem5-network-reset.json": "m2_network_reset_check.json",
    "power-summary.json": "m3_summary.json",
    "thermal-summary.json": "m4_summary.json"
}


def evidence_path(directory, name):
    """Accept a recorded spelling only if the current file is absent and unambiguous."""
    current = Path(directory) / name
    if name not in ARCHIVED_NAMES:
        return current
    archived = current.with_name(ARCHIVED_NAMES[name])
    if archived.exists():
        if current.exists():
            raise ValueError(f"Ambiguous evidence files: {current.name} and {archived.name}")
        return archived
    return current
