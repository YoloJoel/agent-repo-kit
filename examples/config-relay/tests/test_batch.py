"""Batch ingress preserves the same state and per-event error boundary."""
import unittest

from relay import Relay
from test_downstream import emitted, event
from transport import Transport


class BatchTests(unittest.TestCase):
    def test_R04(self):
        transport = Transport()
        relay = Relay(transport, {})
        single_before = relay.accept(event("a", 1))
        batch = relay.accept_many([event("a", 1), event("b", 1), event("a", 2)])
        single_after = relay.accept(event("a", 2))
        self.observation = {"single": [single_before, single_after], "batch": batch, "events": emitted(transport)}
        self.assertEqual(self.observation, {
            "single": ["accepted", "duplicate"], "batch": ["duplicate", "accepted", "accepted"],
            "events": [["events", "a", 1, 0], ["events", "b", 1, 0], ["events", "a", 2, 0]],
        })

    # REQ-RELAY-002
    def test_R05(self):
        transport = Transport()
        relay = Relay(transport, {})
        with self.assertRaises(ValueError) as caught:
            relay.accept_many([event("a", 1), event("a", "bad"), event("b", 1)])
        failed_at = emitted(transport)
        retries = [relay.accept(event("a", 1)), relay.accept(event("b", 1))]
        self.observation = {"error": type(caught.exception).__name__, "before_retry": failed_at,
                            "retry": retries, "events": emitted(transport)}
        self.assertEqual(self.observation, {
            "error": "ValueError", "before_retry": [["events", "a", 1, 0]],
            "retry": ["duplicate", "accepted"], "events": [["events", "a", 1, 0], ["events", "b", 1, 0]],
        })
