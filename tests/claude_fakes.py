"""Offline stand-in for the Anthropic client, for tests of translator callers."""

from __future__ import annotations

import json
from types import SimpleNamespace

PREFIX = "번역-"
MARKER = "keys:\n"


def reply(payload, **usage):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    u = {"input_tokens": 1000, "output_tokens": 100}
    u.update(usage)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], usage=SimpleNamespace(**u))


class EchoClient:
    """Answers every request by prefixing each requested field with PREFIX.

    ``usage`` overrides the reply's token counts (``output_tokens=50000`` costs
    about $0.50 on the static model). ``calls`` records each request. ``fail_when`` is a predicate on the requested
    fields; when it returns True the reply is not JSON, which the translator
    retries once and then raises TranslationError for.
    """

    def __init__(self, fail_when=None, **usage):
        self.calls: list[dict] = []
        self.fail_when = fail_when
        self.usage = usage
        self.messages = self

    def requested_fields(self, call: dict) -> dict[str, str]:
        content = call["messages"][0]["content"]
        return json.loads(content[content.index(MARKER) + len(MARKER):])

    def create(self, **kwargs):
        self.calls.append(kwargs)
        fields = self.requested_fields(kwargs)
        if self.fail_when and self.fail_when(fields):
            return reply("not json", **self.usage)
        return reply({k: PREFIX + v for k, v in fields.items()}, **self.usage)

    @property
    def requested(self) -> list[dict[str, str]]:
        return [self.requested_fields(c) for c in self.calls]


class APILimitError(RuntimeError):
    """Stands in for the Anthropic API refusing a request at the key's limit."""

    status_code = 429


class LimitedClient(EchoClient):
    """An EchoClient whose API key hits its limit after ``allowed`` requests:
    every later request raises APILimitError, as the real API refuses it."""

    def __init__(self, allowed: int, **kwargs):
        super().__init__(**kwargs)
        self.allowed = allowed

    def create(self, **kwargs):
        if len(self.calls) >= self.allowed:
            self.calls.append(kwargs)
            raise APILimitError("usage limit reached for this API key")
        return super().create(**kwargs)


class BatchClient(EchoClient):
    """An EchoClient that also answers message batches, like EchoClient answers requests.

    A batch ends once ``finish()`` is called, or at once with ``instant``.
    ``unanswered`` is a predicate on the requested fields of a request that
    expires instead of being answered. ``calls`` holds only the immediate
    requests; ``batched`` holds each batch's requested fields.
    """

    def __init__(self, *, instant=False, unanswered=None, **kwargs):
        super().__init__(**kwargs)
        self.instant = instant
        self.unanswered = unanswered or (lambda fields: False)
        self.sent: dict[str, list[dict]] = {}
        self.answers: dict[str, list] = {}
        self.ended: set[str] = set()
        self.canceled: list[str] = []
        self.batches = SimpleNamespace(
            create=self._create_batch, retrieve=self._retrieve, results=self._results, cancel=self.canceled.append,
        )

    def with_options(self, **_):
        return self

    @property
    def batched(self) -> list[list[dict[str, str]]]:
        return [[self.requested_fields(r["params"]) for r in requests] for requests in self.sent.values()]

    def finish(self) -> None:
        self.ended |= set(self.sent)

    def _create_batch(self, *, requests):
        batch_id = f"msgbatch_{len(self.sent) + 1}"
        self.sent[batch_id] = json.loads(json.dumps(requests))
        self.answers[batch_id] = [self._answer(request) for request in reversed(requests)]  # the API promises no order
        if self.instant:
            self.ended.add(batch_id)
        return SimpleNamespace(id=batch_id)

    def _retrieve(self, batch_id):
        return SimpleNamespace(processing_status="ended" if batch_id in self.ended else "in_progress")

    def _results(self, batch_id):
        return iter(self.answers[batch_id])

    def _answer(self, request):
        fields = self.requested_fields(request["params"])
        if self.unanswered(fields):
            result = SimpleNamespace(type="expired")
        else:
            text = "not json" if self.fail_when and self.fail_when(fields) else {k: PREFIX + v for k, v in fields.items()}
            result = SimpleNamespace(type="succeeded", message=reply(text, **self.usage))
        return SimpleNamespace(custom_id=request["custom_id"], result=result)
