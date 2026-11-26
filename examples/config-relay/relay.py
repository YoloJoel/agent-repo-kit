from settings import read_limit
from state import SequenceState


class Relay:
    def __init__(self, transport, config):
        self.transport = transport
        self.state = SequenceState(read_limit(config))

    @property
    def limit(self):
        return self.state.limit

    @property
    def latest(self):
        return self.state.latest

    @property
    def epoch(self):
        return self.state.epoch

    def accept(self, payload):
        device, sequence = payload['device'], int(payload['seq'])
        if not device or sequence < 0:
            raise ValueError('invalid event')
        result = self.state.admit(device, sequence)
        if result == 'accepted':
            self.transport.publish('events', {'device': device, 'seq': sequence, 'epoch': self.state.epoch})
        return result

    def accept_many(self, payloads):
        return [self.accept(payload) for payload in payloads]

    def configure(self, config):
        return self.state.configure(read_limit(config))

    def disconnect(self, device):
        self.state.disconnect(device)
