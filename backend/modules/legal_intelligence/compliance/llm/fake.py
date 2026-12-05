"""A client that never touches the network. Tests and the offline default use it."""
from backend.modules.legal_intelligence.compliance.llm.base import LLMClient, LLMError

_DEFAULT = '{"findings": []}'


class FakeClient(LLMClient):
    """Pops scripted responses. Records every (system, user, schema) in `.calls`."""

    def __init__(self, responses=None, raise_on_call=None, model: str = ""):
        self.name = "fake"
        self.model = model
        self.raise_on_call = raise_on_call
        self.calls = []
        self._responses = list(responses) if responses is not None else []

    def complete(self, system, user, schema) -> str:
        self.calls.append((system, user, schema))
        if self.raise_on_call is not None:
            if isinstance(self.raise_on_call, BaseException):
                raise self.raise_on_call
            raise LLMError(str(self.raise_on_call), "bad_output")
        if self._responses:
            return self._responses.pop(0)
        return _DEFAULT
