"""Occupancy uses unique active IDs with a wall-clock grace period, not box count."""

from dataclasses import dataclass

from ai.detection.types import TrackObservation


@dataclass(frozen=True, slots=True)
class ActivePerson:
    observation: TrackObservation
    last_seen: float
    frame_sequence: int


class PeopleCounter:
    def __init__(self, timeout_seconds: float) -> None:
        self.timeout = timeout_seconds
        self._people: dict[int, ActivePerson] = {}

    def reset(self) -> None:
        self._people.clear()

    def retain(self, track_ids: set[int]) -> None:
        """Retire tracks explicitly removed by ByteTrack, including duplicate tracks."""
        for track_id in self._people.keys() - track_ids:
            del self._people[track_id]

    def update(self, observations: list[TrackObservation], now: float, sequence: int) -> None:
        self.active(now)
        for observation in observations:
            self._people[observation.track_id] = ActivePerson(observation, now, sequence)

    def active(self, now: float) -> list[ActivePerson]:
        for track_id, person in list(self._people.items()):
            if now - person.last_seen >= self.timeout:
                del self._people[track_id]
        return sorted(self._people.values(), key=lambda p: p.observation.track_id)
