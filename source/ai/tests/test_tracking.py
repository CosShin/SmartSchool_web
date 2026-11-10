import numpy as np
from ultralytics.engine.results import Boxes

from ai.config import Settings
from ai.detection.person_tracker import PersonTracker


def boxes(rows):
    return Boxes(np.asarray(rows, dtype=np.float32).reshape(-1, 6), (480, 640))


def test_real_bytetrack_preserves_id_through_low_score_and_short_occlusion():
    tracker = PersonTracker(Settings(_env_file=None))
    first = tracker.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 10)
    assert len(first) == 1
    track_id = first[0].track_id
    # A low-confidence person may recover an existing track, but cannot create a new one.
    rescued = tracker.update(boxes([
        [102, 40, 202, 300, 0.25, 0], [400, 50, 500, 300, 0.25, 0],
    ]), 10.1)
    assert [p.track_id for p in rescued] == [track_id]
    assert tracker.update(boxes([]), 10.2) == []
    returned = tracker.update(boxes([[104, 40, 204, 300, 0.9, 0]]), 10.3)
    assert [p.track_id for p in returned] == [track_id]


def test_real_bytetrack_expires_wall_clock_state_without_many_frame_ticks():
    tracker = PersonTracker(Settings(_env_file=None, track_timeout_seconds=2))
    old_id = tracker.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 10)[0].track_id
    tracker.update(boxes([]), 12.1)
    tracker.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 12.2)
    returned = tracker.update(boxes([[101, 40, 201, 300, 0.95, 0]]), 12.3)
    assert len(returned) == 1
    assert returned[0].track_id != old_id


def test_starting_or_resetting_another_room_does_not_reuse_live_track_ids():
    first_room = PersonTracker(Settings(_env_file=None))
    first_id = first_room.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 10)[0].track_id
    second_room = PersonTracker(Settings(_env_file=None, room_id="room2"))
    second_id = second_room.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 10)[0].track_id
    second_room.reset()
    third_id = second_room.update(boxes([[100, 40, 200, 300, 0.95, 0]]), 11)[0].track_id
    assert len({first_id, second_id, third_id}) == 3
    assert first_room.update(boxes([[101, 40, 201, 300, 0.95, 0]]), 11)[0].track_id == first_id
