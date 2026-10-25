from typing import Callable, Any
from src.discovery import SourceDefinition, RawCandidate, DiscoveryError
from src.adapters.nasa_space_apps import parse_candidates as parse_nasa
from src.adapters.university_rover_challenge import parse_candidates as parse_urc

REGISTRY: dict[str, SourceDefinition] = {
    "nasa_space_apps": SourceDefinition(
        source_id="nasa_space_apps",
        name="NASA International Space Apps Challenge",
        source_url="https://www.spaceappschallenge.org",
        access_method="json",
        timeout_seconds=10,
        enabled=True,
    ),
    "university_rover_challenge": SourceDefinition(
        source_id="university_rover_challenge",
        name="University Rover Challenge / Mars Society",
        source_url="https://urc.marssociety.org",
        access_method="html",
        timeout_seconds=10,
        enabled=True,
    ),
}

ADAPTER_MAP: dict[str, Callable[..., list[RawCandidate]]] = {
    "nasa_space_apps": parse_nasa,
    "university_rover_challenge": parse_urc,
}

def get_registered_source(source_id: str) -> SourceDefinition:
    if source_id not in REGISTRY:
        raise KeyError(f"Source ID '{source_id}' is not in the source registry.")
    return REGISTRY[source_id]
