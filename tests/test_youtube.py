"""
Checks for attaching YouTube recordings to meetings. Run:

    python -m unittest discover tests

No network: they build a small video cache by hand. The March 19, 2024 case is
the real one — closed session stopped the stream, so council has two videos.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import youtube  # noqa: E402


def video(vid, title, published, title_date=None, body="council", special=False):
    return {
        "url": f"https://www.youtube.com/watch?v={vid}", "title": title,
        "published": published, "local_date": published[:10] if published else None,
        "title_date": title_date, "body": body, "special": special,
    }


def url(vid):
    return f"https://www.youtube.com/watch?v={vid}"


PART1 = video("part1", "Council Meeting March 19, 2024", "2024-03-20T11:18:18Z", "2024-03-19")
PART2 = video("part2", "Council Meeting March 19, 2024", "2024-03-20T12:00:58Z", "2024-03-19")
CACHE = {"part1": PART1, "part2": PART2}


def meeting(date="2024-03-19", **kw):
    return {"date": date, "meeting_type": "Regular", "video_url": None, **kw}


class SecondRecording(unittest.TestCase):
    def test_both_parts_attached_to_a_new_meeting(self):
        m = meeting()
        youtube.attach_labelled([m], CACHE, "council")
        self.assertEqual(m["video_url"], url("part1"))
        self.assertEqual([v["url"] for v in m["videos"]], [url("part1"), url("part2")])

    def test_second_part_added_to_a_meeting_that_already_has_one(self):
        # What the live data looked like: part 1 attached on an earlier run.
        m = meeting(video_url=url("part1"))
        changed = youtube.attach_labelled([m], CACHE, "council")
        self.assertEqual(changed, 1)
        self.assertEqual(m["video_url"], url("part1"))
        self.assertEqual([v["url"] for v in m["videos"]], [url("part1"), url("part2")])
        self.assertEqual(m["videos"][1]["title"], "Council Meeting March 19, 2024")

    def test_rerun_changes_nothing(self):
        m = meeting(video_url=url("part1"))
        youtube.attach_labelled([m], CACHE, "council")
        before = dict(m)
        self.assertEqual(youtube.attach_labelled([m], CACHE, "council"), 0)
        self.assertEqual(m, before)

    def test_listed_in_upload_order_even_if_part_two_was_attached_first(self):
        m = meeting(video_url=url("part2"))
        youtube.attach_labelled([m], CACHE, "council")
        self.assertEqual(m["video_url"], url("part1"))
        self.assertEqual([v["url"] for v in m["videos"]], [url("part1"), url("part2")])

    def test_single_video_keeps_the_old_shape(self):
        m = meeting()
        youtube.attach_labelled([m], {"part1": PART1}, "council")
        self.assertEqual(m["video_url"], url("part1"))
        self.assertNotIn("videos", m)

    def test_video_on_another_meeting_is_not_borrowed(self):
        other = meeting("2024-04-02", video_url=url("part2"))
        other_cache = {"part1": PART1, "part2": {**PART2, "title_date": "2024-04-02"}}
        m = meeting(video_url=url("part1"))
        youtube.attach_labelled([m, other], other_cache, "council")
        self.assertNotIn("videos", m)

    def test_cancelled_meeting_is_skipped(self):
        m = meeting(cancelled=True)
        youtube.attach_labelled([m], CACHE, "council")
        self.assertIsNone(m["video_url"])

    def test_other_bodies_videos_stay_out(self):
        adj = video("adj", "Committee of Adjustment March 19, 2024", "2024-03-20T10:33:45Z",
                    "2024-03-19", body="adjustment")
        m = meeting(video_url=url("part1"))
        youtube.attach_labelled([m], {**CACHE, "adj": adj}, "council")
        self.assertEqual([v["url"] for v in m["videos"]], [url("part1"), url("part2")])

    def test_regular_and_special_on_one_day_do_not_swap(self):
        special = video("sp", "Special Council Meeting March 19, 2024", "2024-03-19T20:00:00Z",
                        "2024-03-19", special=True)
        reg, spec = meeting(video_url=url("part1")), meeting(meeting_type="Special")
        youtube.attach_labelled([reg, spec], {**CACHE, "sp": special}, "council")
        self.assertEqual([v["url"] for v in reg["videos"]], [url("part1"), url("part2")])
        self.assertEqual(spec["video_url"], url("sp"))
        self.assertNotIn("videos", spec)


class Chapters(unittest.TestCase):
    def test_reads_timestamp_lines(self):
        text = "Agenda\n0:00 Call to order\n(12:30) Delegations\n1:02:15 - By-laws\n"
        self.assertEqual(youtube.parse_chapters(text), [
            {"start": 0, "title": "Call to order"},
            {"start": 750, "title": "Delegations"},
            {"start": 3735, "title": "By-laws"},
        ])

    def test_times_that_are_not_chapters_are_ignored(self):
        self.assertEqual(youtube.parse_chapters("6:00 pm start\n7:30 pm break\n9:00 pm end"), [])
        self.assertEqual(youtube.parse_chapters("0:00 Start\n5:00 One more"), [])
        self.assertEqual(youtube.parse_chapters(""), [])


if __name__ == "__main__":
    unittest.main()
