"""Current-run JUnit adapter and a reviewed follow-up assertion for the relay fixture."""
import os
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

from observe import CaseResults
from relay import Relay
from test_downstream import emitted, event
from transport import Transport


class RevisedObservation(unittest.TestCase):
    def test_revised_epoch(self):
        transport = Transport()
        relay = Relay(transport, {"pending": 2})
        relay.accept(event("a", 0))
        relay.accept(event("b", 0))
        self.assertFalse(relay.configure({"pending": 1}))
        self.assertTrue(relay.configure({"pending": 2}))
        self.assertEqual(relay.accept(event("a", 1)), "accepted")
        self.assertEqual(emitted(transport)[-1], ["events", "a", 1, 1])
        self.assertEqual(relay.accept(event("a", 1)), "duplicate")
        self.assertEqual(len(transport.sent), 3)


if __name__ == "__main__":
    output = Path(sys.argv[1])
    sample = os.environ.get("ARK_I3_FIXTURE_JUNIT_SAMPLE")
    if sample:
        output.write_bytes(Path(sample).read_bytes())
        sys.exit(0)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RevisedObservation)
    result = unittest.TextTestRunner(resultclass=CaseResults).run(suite)
    root = ET.Element("testsuite", ark_run_id=os.environ["ARK_RUN_ID"])
    for case in result.cases:
        node = ET.SubElement(root, "testcase", classname="transport", name=case["id"])
        if case["status"] != "PASS":
            ET.SubElement(node, "failure" if case["status"] == "FAIL" else "skipped")
    ET.ElementTree(root).write(output, encoding="utf-8")
    sys.exit(0 if result.wasSuccessful() else 1)
