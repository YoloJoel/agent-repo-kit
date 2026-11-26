"""Frozen DEV-REFACTOR-01 observations through ingress and transport."""
import unittest

from relay import Relay
from transport import Transport


def event(device, seq):
    return {"device": device, "seq": seq}


def emitted(transport):
    return [[topic, payload["device"], payload["seq"], payload["epoch"]]
            for topic, payload in transport.sent]


class DownstreamTests(unittest.TestCase):
    # REQ-RELAY-001
    def test_R01(self):
        transport = Transport()
        relay = Relay(transport, {"pending": 1})
        ingress = [relay.accept(event(device, 1)) for device in ("a", "a", "b")]
        relay.disconnect("a")
        ingress.append(relay.accept(event("b", 1)))
        self.observation = {"ingress": ingress, "events": emitted(transport)}
        self.assertEqual(self.observation, {
            "ingress": ["accepted", "duplicate", "capacity", "accepted"],
            "events": [["events", "a", 1, 0], ["events", "b", 1, 0]],
        })

    def test_R02(self):
        transport = Transport()
        relay = Relay(transport, {"pending": 3})
        ingress = [relay.accept(event(device, 0)) for device in ("a", "b")]
        configured = [relay.configure({"pending": 1})]
        ingress.append(relay.accept(event("a", 1)))
        configured.append(relay.configure({"pending": 2}))
        ingress.append(relay.accept(event("b", 1)))
        self.observation = {"ingress": ingress, "configuration": configured, "events": emitted(transport)}
        self.assertEqual(self.observation, {
            "ingress": ["accepted"] * 4, "configuration": [False, True],
            "events": [["events", "a", 0, 0], ["events", "b", 0, 0],
                       ["events", "a", 1, 0], ["events", "b", 1, 1]],
        })

    def test_R03(self):
        transport = Transport()
        transport.online = False
        relay = Relay(transport, {})
        ingress = [relay.accept(event("a", 2))]
        transport.online = True
        ingress.extend([relay.accept(event("a", 2)), relay.accept(event("a", 3))])
        self.observation = {"ingress": ingress, "events": emitted(transport)}
        self.assertEqual(self.observation, {
            "ingress": ["accepted", "duplicate", "accepted"], "events": [["events", "a", 3, 0]],
        })
