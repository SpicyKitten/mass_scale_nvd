import json


class Placeholder(object):

    class Encoder(json.JSONEncoder):
        def default(self, o):
            if isinstance(o, Placeholder):
                return o.message
            return json.JSONEncoder.default(self, o)

    def __init__(self, message, truthy=True):
        self.message = message
        self.truthy = truthy

    def __repr__(self):
        return f"Placeholder<{self.message}>"

    def __str__(self):
        return f"{self.message}"

    def __bool__(self):
        return self.truthy


_ALL = Placeholder("ALL")
_FAILED = Placeholder("FAILED", truthy=False)
_FLAT = Placeholder("FLAT")
_INVALID = Placeholder("INVALID", truthy=False)
_KEYS = Placeholder("KEYS")
_MATCH = Placeholder("MATCH")
_METADATA = Placeholder("METADATA")
_MISMATCH = Placeholder("MISMATCH")
_MISSING = Placeholder("MISSING", truthy=False)
_NO_FILE = Placeholder("NO FILE", truthy=False)
_PRESENT = Placeholder("PRESENT")
_VALUES = Placeholder("VALUES")
