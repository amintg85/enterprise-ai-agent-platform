import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
import app


class RelayOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(delete=False)
        self.tmp.close()
        app.DB_PATH = Path(self.tmp.name)
        app.init_db()

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)

    def test_seeded_workflows_are_available(self):
        ids = {item["id"] for item in app.workflow_rows()}
        self.assertEqual(ids, {"support-triage", "incident-brief"})

    def test_support_triage_returns_traceable_output(self):
        workflow = next(w for w in app.workflow_rows() if w["id"] == "support-triage")
        output, trace = app.execute(workflow, {"message": "Checkout is down with a 500 error"})
        self.assertEqual(output["category"], "incident")
        self.assertEqual(output["route"], "engineering")
        self.assertEqual([x["status"] for x in trace], ["completed"] * 3)

    def test_empty_input_is_rejected(self):
        workflow = app.workflow_rows()[0]
        with self.assertRaises(ValueError):
            app.execute(workflow, {"message": ""})


if __name__ == "__main__":
    unittest.main()
