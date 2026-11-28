"""Synthetic batch workload with countable digest work."""
import hashlib


def run_batch(values, passes):
    results = []
    operations = 0
    for text in values:
        payload = text.encode()
        for _ in range(passes):
            result = hashlib.sha256(payload).hexdigest()
            operations += 1
        results.append(result)
    return results, operations
