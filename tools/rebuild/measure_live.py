"""Witness native invocations in this process. Keep only hashes of inputs and command modes."""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import subprocess

_active = ContextVar('measurement', default=None)


class Witness:
    def __init__(self, binary):
        self.binary = Path(binary).resolve()
        self.calls = Counter()

    def require(self, hashes, *flags):
        expected = Counter((value, flags) for value in hashes)
        if not expected or expected - self.calls:
            raise ValueError('missing live observations')


@contextmanager
def record(binary):
    witness = Witness(binary)
    token = _active.set(witness)
    try:
        yield witness
    finally:
        _active.reset(token)


def run(binary, data, *flags):
    witness = _active.get()
    if witness and Path(binary).resolve() != witness.binary:
        raise ValueError('different reader')
    out = subprocess.run([binary, *flags], input=data, check=True, capture_output=True, timeout=15)
    result = json.loads(out.stdout)
    if not isinstance(result, dict) or out.stderr:
        raise ValueError('unexpected reader response')
    if witness:
        witness.calls[sha256(data).hexdigest(), flags] += 1
    return result
