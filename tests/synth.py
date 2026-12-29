"""Builders for fabricated transcript records. Nothing here comes from a real session."""
import json
from datetime import datetime, timedelta, timezone

import gait

END = datetime(2026, 6, 15, tzinfo=timezone.utc)
START = END - timedelta(days=7)


class Thread:
    """One transcript file being written."""

    def __init__(self, name="s1", sub=False, session=None, at=END - timedelta(days=1)):
        self.name, self.sub, self.session = name, sub, session or name
        self.lines, self.at, self.n = [], at, 0

    def add(self, type_, **fields):
        self.n += 1
        fields = {"type": type_, "uuid": f"{self.name}-u{self.n}",
                  "timestamp": (self.at + timedelta(seconds=self.n)).isoformat(), **fields}
        self.lines.append(json.dumps(fields))
        return self

    def call(self, name, args, output="ok", error=False, context=1000, id=None):
        """One model request that makes one tool call, plus its result."""
        id = id or f"{self.name}-c{self.n}"
        self.request(context=context, id=id, content=[
            {"type": "tool_use", "id": id, "name": name, "input": args}])
        return self.add("user", message={"content": [
            {"type": "tool_result", "tool_use_id": id, "content": output, "is_error": error}]})

    def request(self, context=1000, output=10, id=None, content=None, usage=True, **extra):
        id = id or f"{self.name}-r{self.n}"
        message = {"id": id, "content": content or []}
        if usage:
            message["usage"] = {"input_tokens": context, "cache_creation_input_tokens": 0,
                                "cache_read_input_tokens": 0, "output_tokens": output}
        return self.add("assistant", requestId="q" + id, message=message, **extra)

    def source(self, number=0):
        return number, self.sub, self.session, list(self.lines)


def parsed(*threads):
    stats = gait.new_stats()
    return gait.parse([t.source(i) for i, t in enumerate(threads)], START, END, stats)


def measured(*threads):
    return gait.measure(parsed(*threads))


def titles(*threads):
    return [f[0] for f in gait.diagnose(measured(*threads))]
