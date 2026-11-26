class SequenceState:
    """Own the watermark, capacity and configuration epoch shared by both entries."""

    def __init__(self, limit):
        self.limit = limit
        self.latest = {}
        self.epoch = 0

    def admit(self, device, sequence):
        if sequence <= self.latest.get(device, -1):
            return 'duplicate'
        if device not in self.latest and len(self.latest) >= self.limit:
            return 'capacity'
        self.latest[device] = sequence
        return 'accepted'

    def configure(self, limit):
        if limit < len(self.latest):
            return False
        self.limit = limit
        self.epoch += 1
        return True

    def disconnect(self, device):
        self.latest.pop(device, None)
