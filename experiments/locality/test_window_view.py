"""Check that the offline view preserves the evidence and the limits used for selection."""
from unittest import TestCase
from unittest.mock import patch

from . import window_view as view
from .device_votes import AC, TLE
from collect import Invalid


class Display(TestCase):
    def setUp(self):
        a, b = self.names = ["p/gcc-x/one", "p/gcc-x/two/short"]
        self.groups = dict(history={b, a})
        self.good = dict(cpu0=[TLE, AC, AC], cpu2=[AC, AC, AC])
        self.late = dict(cpu0=[AC, TLE, TLE], cpu2=[TLE, TLE, TLE])
        self.mixed = dict(cpu0=[TLE, AC, TLE], cpu2=[AC, AC, AC])
        clocks = {name: [1, 2, 3, 4] for name in self.names}
        self.data = dict(votes={(name, 16): self.good for name in self.names}, native=clocks,
                         readings=dict(installed=clocks, base=clocks, plus=clocks),
                         changed=dict(installed=clocks, plus=clocks))
        self.plan = dict(grids={"p": [3, 4, 16]}, targets={"p/gcc-x": dict(ms=4)})
        self.votes = {(name, ms): self.good for name in self.names for ms in (3, 4, 16)}
        self.votes[a, 4] = self.mixed
        self.votes[b, 4] = self.late
        self.votes[a, 16] = self.mixed
        self.controls = {a: [1, None, 1, 1], b: [1, 2, 3, 4]}

    def rows(self, later=None):
        first = self.votes, self.controls
        second = first if later is None else later
        return list(view.programs(self.groups, self.data, self.plan, first, second,
                                  view.repeat.combine(first, second)))

    def test_repeated_timeout_must_use_the_same_input(self):
        a, b = self.names
        later = dict(self.votes)
        later[a, 4], later[b, 4] = self.late, self.good
        item, = self.rows((later, {a: [3] * 4, b: [2] * 4}))
        row = item["runs"][2]
        self.assertEqual((row["actual"], row["repeat"], row["pooled"]), (TLE, TLE, None))
        self.assertEqual(row["repeated_votes"], ["011111", "100000"])
        self.assertEqual(item["cases"][0]["later"], [3] * 4)
        self.assertNotIn("pooled", item["runs"][0])

    def test_separate_reference_and_control_at_the_same_deadline(self):
        item, = self.rows()
        self.assertEqual([case["name"] for case in item["cases"]], ["one", "two/short"])
        self.assertEqual(item["cases"][0]["control"], [1, None, 1, 1])
        self.assertEqual(item["cases"][1]["predictions"].keys(), set(view.results.CLIENTS))
        self.assertEqual([(r["role"], r["ms"], r["actual"]) for r in item["runs"]],
                         [("history", 16, AC), ("others", 3, AC), ("targeted", 4, TLE), ("controls", 16, None)])
        self.assertEqual(item["runs"][2]["votes"], ["101000", "011111"])
        self.assertEqual(view.encode(self.good), "100000")

    def test_wont_display_bad_vote_counts_statuses_durations_or_partial_panels(self):
        for bad in (dict(cpu0=[AC, TLE]), dict(self.good, cpu2=[AC, AC, "invalid"])):
            with self.assertRaises(Invalid):
                view.encode(bad)
        for values in ([1] * 3, [None] * 4, [True] * 4, [2**53] * 4, [0] * 4):
            with self.assertRaises(Invalid):
                view.times(values)
        del self.votes[self.names[0], 3]
        with self.assertRaisesRegex(Invalid, "grid"):
            self.rows()

    def test_json_cannot_close_the_data_element(self):
        with patch.object(view, "payload", return_value=dict(value="</script><a>")):
            html = view.html()
        self.assertIn(r"\u003c/script>\u003ca>", html)
        self.assertNotIn("__PAYLOAD__", html)
        self.assertNotIn("<script src=", html)
        self.assertIn("default-src 'none'", html)
