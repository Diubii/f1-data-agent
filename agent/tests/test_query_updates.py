import unittest
from unittest.mock import patch

from f1agent.json_tools import query_updates, read_event


def event(season, name, team, updates):
    pdf = f"Data/UpdateData/{season}/{name}.pdf"
    return {
        "season": season,
        "event": name,
        "source": {"file": f"{name}.pdf", "path": pdf},
        "teams": [{"team": team, "pages": [7], "noUpdates": not updates, "updates": updates}],
    }


class QueryUpdatesTest(unittest.TestCase):
    def setUp(self):
        events = patch("f1agent.json_tools._events", return_value=(
            event(2024, "Miami Grand Prix", "mclaren", [
                {"component": "Rear Wing", "reasonCategory": "Performance", "description": "Changed profile"},
                {"component": "rear wing", "reasonCategory": "Circuit specific"},
            ]),
            event(2024, "Monaco Grand Prix", "mclaren", []),
            event(2025, "Miami Grand Prix", "ferrari", [
                {"component": "Floor Edge", "reasonCategory": "Performance"},
            ]),
        ))
        events.start()
        self.addCleanup(events.stop)

    def call(self, tool, **args):
        return tool.invoke({"type": "tool_call", "id": "test", "name": tool.name, "args": args})

    def test_total_is_compact_and_retains_pdf_references(self):
        result = self.call(query_updates, season="2024", team="mclaren")
        self.assertEqual(result.content.splitlines(), [
            "Filters: season=2024, team=mclaren",
            "TOTAL updates: 2",
            "Source: FIA Car Presentation Submissions",
        ])
        self.assertEqual([(source["path"], source["page"]) for source in result.artifact], [
            ("Data/UpdateData/2024/Miami Grand Prix.pdf", 7),
            ("Data/UpdateData/2024/Monaco Grand Prix.pdf", 7),
        ])

    def test_requested_breakdowns_cover_the_filtered_total(self):
        for group_by, expected in (
            ("team", "By team: mclaren 2, ferrari 1"),
            ("reason", "By reason: Performance 2, Circuit specific 1"),
            ("component", "By component: rear wing 2, floor edge 1"),
            ("season", "By season: 2024 2, 2025 1"),
            ("grand_prix", "By Grand Prix: 2024 Miami Grand Prix 2, 2024 Monaco Grand Prix 0, 2025 Miami Grand Prix 1"),
        ):
            with self.subTest(group_by=group_by):
                result = self.call(query_updates, group_by=group_by)
                self.assertIn("TOTAL updates: 3", result.content)
                self.assertEqual([line for line in result.content.splitlines() if line.startswith("By ")], [expected])
                self.assertEqual(len(result.artifact), 3)

    def test_breakdown_is_computed_after_filtering(self):
        result = self.call(query_updates, season=2024, component="rear wing", reason_category="Performance", group_by="reason")
        self.assertIn("TOTAL updates: 1", result.content)
        self.assertIn("By reason: Performance 1", result.content)

    def test_event_details_are_available_on_request(self):
        result = self.call(read_event, season=2024, grand_prix="Miami", team="mclaren")
        self.assertIn("Changed profile", result.content)
        self.assertEqual(result.artifact[0]["page"], 7)
