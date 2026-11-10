from ai.detection.people_counter import PeopleCounter
from ai.detection.person_tracker import TrackObservation


def person(track_id, confidence=0.9):
    return TrackObservation(track_id, (10, 20, 90, 190), confidence)


def test_counts_unique_ids_and_tolerates_a_short_detection_gap():
    counter = PeopleCounter(2)
    counter.update([person(12), person(12), person(15)], 10, 1)
    assert len(counter.active(10)) == 2
    counter.update([], 11, 2)
    assert {p.observation.track_id for p in counter.active(11.99)} == {12, 15}
    assert counter.active(12) == []


def test_timeout_is_per_person_and_not_extended_by_other_people():
    counter = PeopleCounter(2)
    counter.update([person(12), person(15)], 10, 1)
    counter.update([person(15)], 11.5, 2)
    assert [p.observation.track_id for p in counter.active(12)] == [15]
    counter.reset()
    assert counter.active(12) == []


def test_explicit_tracker_retirement_does_not_keep_duplicate_id_for_timeout():
    counter = PeopleCounter(2)
    counter.update([person(12), person(15)], 10, 1)
    # The tracker still holds a temporarily lost ID 15; it has retired ID 12.
    counter.retain({15, 18})
    assert [p.observation.track_id for p in counter.active(10.1)] == [15]
