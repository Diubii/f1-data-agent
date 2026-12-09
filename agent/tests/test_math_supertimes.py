import unittest
from unittest.mock import patch

from f1agent.math_tools import div_numbers, mul_numbers
from f1agent.openf1_tools import supertimes


class MulDivTest(unittest.TestCase):
    def test_mul_multiplies_every_figure(self):
        self.assertEqual(mul_numbers.invoke({"numbers": [2.5, 4]}), "Product of 2 numbers: 2.5 × 4 = 10")
        self.assertIn("= 30", mul_numbers.invoke({"numbers": "2, 3, 5"}))
        self.assertIn("No numbers to multiply", mul_numbers.invoke({"numbers": "query_updates"}))

    def test_div_divides_and_refuses_zero(self):
        self.assertEqual(div_numbers.invoke({"dividend": 58, "divisor": 32}), "Quotient: 58 / 32 = 1.8125")
        self.assertEqual(div_numbers.invoke({"dividend": "33", "divisor": "12"}), "Quotient: 33 / 12 = 2.75")
        self.assertEqual(div_numbers.invoke({"dividend": 1, "divisor": 0}), "Cannot divide 1 by 0.")
        self.assertIn("No number", div_numbers.invoke({"dividend": "Williams", "divisor": 2}))


SESSIONS = [
    {"session_key": 1, "session_name": "Practice 1", "date_start": "2024-08-30T11:30"},
    {"session_key": 2, "session_name": "Qualifying", "date_start": "2024-08-31T14:00"},
    {"session_key": 3, "session_name": "Race", "date_start": "2024-09-01T13:00"},
]
LAPS = {
    1: [{"driver_number": 4, "lap_duration": 79.0}, {"driver_number": 23, "lap_duration": 80.5}],
    2: [{"driver_number": 4, "lap_duration": 79.327}, {"driver_number": 23, "lap_duration": 80.299}],
    3: [{"driver_number": 4, "lap_duration": 81.432}, {"driver_number": 23, "lap_duration": None}],
}
DRIVERS = {
    4: {"full_name": "Lando NORRIS", "team_name": "McLaren"},
    23: {"full_name": "Alexander ALBON", "team_name": "Williams"},
}


def fake_get(endpoint, **params):
    if endpoint == "sessions":
        return SESSIONS, "https://api.openf1.org/v1/sessions?meeting_key=9"
    return LAPS[params["session_key"]], f"https://api.openf1.org/v1/laps?session_key={params['session_key']}"


class SupertimesTest(unittest.TestCase):
    def run_tool(self, sessions):
        with (
            patch("f1agent.openf1_tools._resolve_session", return_value=(3, None)),
            patch("f1agent.openf1_tools._session", return_value={"meeting_key": 9}),
            patch("f1agent.openf1_tools._session_label", return_value="2024 Italian Grand Prix, Race"),
            patch("f1agent.openf1_tools._drivers", return_value=DRIVERS),
            patch("f1agent.openf1_tools._get", side_effect=fake_get),
        ):
            return supertimes.func(season=2024, grand_prix="Italian", sessions=sessions)

    def test_weekend_includes_practice(self):
        text, sources = self.run_tool("weekend")
        self.assertIn("1. McLaren: 100.000% (1:19.000, fastest)", text)
        self.assertIn("2. Williams: 101.644% (1:20.299, +1.299s), #23 Alexander ALBON (Williams), Qualifying", text)
        self.assertEqual(len(sources), 4)

    def test_competitive_skips_practice(self):
        text, sources = self.run_tool("competitive")
        self.assertIn("(competitive sessions only: Qualifying, Race)", text)
        self.assertIn("2. Williams: 101.225% (1:20.299, +0.972s)", text)
        self.assertNotIn("laps?session_key=1", " ".join(s["url"] for s in sources))


if __name__ == "__main__":
    unittest.main()
