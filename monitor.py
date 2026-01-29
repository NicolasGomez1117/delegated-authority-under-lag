from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

UNKNOWN = "unknown"


@dataclass
class Artifact:
    source: Optional[str]
    publication_time: Optional[datetime]
    delegated_scope: Optional[str]
    state_change_time: Optional[datetime]
    interpretation_time: Optional[datetime]


def _parse_time(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _load_artifact(obj: Dict[str, Any]) -> Artifact:
    return Artifact(
        source=obj.get("source"),
        publication_time=_parse_time(obj.get("published_at") or obj.get("publication_time")),
        delegated_scope=obj.get("delegated_scope"),
        state_change_time=_parse_time(obj.get("references_state_at") or obj.get("state_change_time")),
        interpretation_time=_parse_time(obj.get("interpretation_time")),
    )


def load_artifacts(path: Path) -> List[Artifact]:
    artifacts: List[Artifact] = []
    if path.is_file():
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return artifacts
        if isinstance(data, list):
            for obj in data:
                if isinstance(obj, dict):
                    artifacts.append(_load_artifact(obj))
        elif isinstance(data, dict):
            artifacts.append(_load_artifact(data))
        return artifacts

    for file_path in sorted(path.glob("*.json")):
        try:
            data = json.loads(file_path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, list):
            for obj in data:
                if isinstance(obj, dict):
                    artifacts.append(_load_artifact(obj))
        elif isinstance(data, dict):
            artifacts.append(_load_artifact(data))
    return artifacts


def _seconds_delta(later: Optional[datetime], earlier: Optional[datetime]) -> Optional[float]:
    if later is None or earlier is None:
        return None
    return (later - earlier).total_seconds()


def compute_freshness_delta(
    publication_time: Optional[datetime],
    evaluation_time: Optional[datetime],
) -> Optional[float]:
    if evaluation_time is None:
        return None
    return _seconds_delta(evaluation_time, publication_time)


def compute_coordination_latency(
    publication_time: Optional[datetime],
    state_change_time: Optional[datetime],
) -> Optional[float]:
    return _seconds_delta(publication_time, state_change_time)

def emit_report(
    artifacts: List[Artifact],
    evaluation_time: Optional[datetime] = None,
) -> Dict[str, Any]:
    if evaluation_time is None:
        latest_publication = max(
            (a.publication_time for a in artifacts if a.publication_time is not None),
            default=None,
        )
        evaluation_time = latest_publication

    reports: List[Dict[str, Any]] = []
    for artifact in artifacts:
        freshness = compute_freshness_delta(artifact.publication_time, evaluation_time)
        latency = compute_coordination_latency(
            artifact.publication_time,
            artifact.state_change_time,
        )
        reports.append(
            {
                "source": artifact.source or UNKNOWN,
                "publication_time": artifact.publication_time.isoformat() if artifact.publication_time else UNKNOWN,
                "references_state_at": artifact.state_change_time.isoformat()
                if artifact.state_change_time
                else UNKNOWN,
                "delegated_scope": artifact.delegated_scope or UNKNOWN,
                "freshness_delta_seconds": freshness if freshness is not None else UNKNOWN,
                "coordination_latency_seconds": latency if latency is not None else UNKNOWN,
            }
        )

    return {
        # This monitor is a measurement instrument, not a gate.
        "delegation_under_lag": UNKNOWN,
        "artifacts": reports,
    }


def main() -> None:
    evaluation_time_raw = None
    if len(sys.argv) > 1:
        evaluation_time_raw = sys.argv[1]
    if evaluation_time_raw is None:
        evaluation_time_raw = os.environ.get("EVALUATION_TIME")

    evaluation_time = _parse_time(evaluation_time_raw) if evaluation_time_raw else None

    base = Path(__file__).parent
    inputs_dir = base / "inputs" / "artifacts"
    artifacts = load_artifacts(inputs_dir)
    report = emit_report(artifacts, evaluation_time=evaluation_time)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
