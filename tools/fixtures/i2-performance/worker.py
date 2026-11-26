"""Neutral miniature service used only for development qualification."""
from hashlib import sha256
from functools import lru_cache


@lru_cache(maxsize=128)
def calculate(value):
    return sum(sha256(f"{value}:{part}".encode()).digest()[0] for part in range(1400))


class Pool:
    def __init__(self, capacity):
        self.capacity = capacity
        self.holders = set()
        self.state = {}

    def claim(self, domain):
        if domain in self.holders or len(self.holders) >= self.capacity:
            return False
        self.holders.add(domain)
        return True

    def emit(self, domain, value, mode, incident=False):
        if not self.claim(domain):
            return None
        try:
            if incident:
                raise RuntimeError("injected domain failure")
            if mode == "fault" and domain == "right":
                return None
            if mode == "omit" and value % 2:
                return None
            if mode in {"original", "slow"}:
                calculate.cache_clear()
            if mode == "original":
                for _ in range(3):
                    calculate(value)
                    calculate.cache_clear()
            if mode == "slow":
                for offset in range(1, 12):
                    calculate(value + offset)
            output = calculate(value)
            self.state["shared" if mode == "bleed" else domain] = output
            return output
        finally:
            if mode != "leak":
                self.holders.remove(domain)
