"""Library progress and course path (owner, STOP 2 B1 and B2, 19 Dec 2026): what is counted, what Continue opens,
and each chapter's count, run on the real course (dashboard/assets/library.js) in node."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
LIBJS = (ROOT / "dashboard" / "assets" / "library.js").read_text(encoding="utf-8")
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")


def progress(read, right):
    """libProgress on the real course, with these lesson ids read and these quick checks answered right."""
    start, end = "function libProgress(", "\n// the hero's progress line"
    fn = start + JS.split(start, 1)[1].split(end, 1)[0]
    src = ("const window = {};\n" + LIBJS + "\nconst LIB = window.GEX_LIBRARY;\n" + fn
           + f"\nconst P = libProgress(LIB.lessons, LIB.chapters, new Set({json.dumps(read)}), new Set({json.dumps(right)}));"
           + "\nconsole.log(JSON.stringify({...P, next: P.next && P.next.id,"
           + " ids: LIB.lessons.map(l => [l.id, l.chapter, !!l.quiz]), chs: LIB.chapters}));")
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Progress(unittest.TestCase):
    def test_a_new_reader_starts_at_the_first_lesson(self):
        P = progress([], [])
        ids = [i for i, _, _ in P["ids"]]
        self.assertEqual((P["n"], P["done"], P["right"], P["next"]), (len(ids), 0, 0, ids[0]))
        self.assertEqual(P["quizzes"], sum(1 for _, _, q in P["ids"] if q))
        # every chapter that has lessons, in course order, each opening its own first lesson
        chapters = [k for k, _ in P["chs"] if any(c == k for _, c, _ in P["ids"])]
        self.assertEqual([c["k"] for c in P["chapters"]], chapters)
        for c in P["chapters"]:
            mine = [i for i, ch, _ in P["ids"] if ch == c["k"]]
            self.assertEqual((c["n"], c["done"], c["open"]), (len(mine), 0, mine[0]))
        self.assertEqual(sum(c["n"] for c in P["chapters"]), P["n"])

    def test_continue_is_the_first_unread_lesson_in_course_order(self):
        ids = [i for i, _, _ in progress([], [])["ids"]]
        P = progress([ids[0], ids[1], ids[3]], [])
        self.assertEqual((P["done"], P["next"]), (3, ids[2]))           # a gap is filled before going on

    def test_a_finished_chapter_opens_its_first_lesson_again(self):
        P0 = progress([], [])
        first = P0["chapters"][0]
        mine = [i for i, ch, _ in P0["ids"] if ch == first["k"]]
        P = progress(mine, [])
        c = P["chapters"][0]
        self.assertEqual((c["done"], c["n"], c["open"]), (len(mine), len(mine), mine[0]))
        self.assertEqual(P["next"], P["chapters"][1]["open"])

    def test_everything_read_leaves_nothing_to_continue(self):
        ids = [i for i, _, _ in progress([], [])["ids"]]
        P = progress(ids, ids)
        self.assertIsNone(P["next"])
        self.assertEqual((P["done"], P["right"]), (P["n"], P["quizzes"]))

    def test_only_lessons_with_a_quick_check_count_as_right(self):
        P0 = progress([], [])
        quiz = [i for i, _, q in P0["ids"] if q]
        P = progress([], quiz[:2] + ["not-a-lesson"])                   # an unknown id is never counted
        self.assertEqual(P["right"], 2)


class Page(unittest.TestCase):
    def test_the_path_has_its_place_and_the_quiz_keeps_its_result(self):
        self.assertIn('<div class="lib-path" id="libPath" aria-label="Course path"></div>', HTML)
        self.assertIn('<span id="libCont"></span>', HTML)
        self.assertIn('libRight.add(L.id); saveRight();', JS)
        self.assertIn('store.get("gex.libright", "[]")', JS)
        self.assertIn("quick checks right", JS)


if __name__ == "__main__":
    unittest.main()
