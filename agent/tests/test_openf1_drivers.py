import unittest
from unittest.mock import patch

from f1agent.openf1_tools import _numbers


class OpenF1DriverFilterTest(unittest.TestCase):
    def test_driver_filter_accepts_both_name_orders(self):
        drivers = {
            16: {
                "full_name": "Charles LECLERC",
                "first_name": "Charles",
                "last_name": "Leclerc",
                "name_acronym": "LEC",
                "team_name": "Ferrari",
            },
            55: {"full_name": "Carlos SAINZ", "last_name": "Sainz", "team_name": "Ferrari"},
        }
        with patch("f1agent.openf1_tools._drivers", return_value=drivers):
            for name in ("Leclerc, Charles", "Charles Leclerc", "Leclerc", "LEC", "16"):
                with self.subTest(driver=name):
                    self.assertEqual(_numbers(9590, name, "Ferrari"), {16})
            self.assertEqual(_numbers(9590, "Leclerc, Charles", "McLaren"), set())
            self.assertEqual(_numbers(9590, "Unknown, Charles", "Ferrari"), set())
