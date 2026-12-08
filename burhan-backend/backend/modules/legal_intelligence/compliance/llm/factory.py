"""Build the client named by the config. The external-provider check runs before any client is returned."""
from backend.modules.legal_intelligence.compliance.llm.base import LLMClient, LLMError
from backend.modules.legal_intelligence.compliance.llm.fake import FakeClient
from backend.modules.legal_intelligence.compliance.llm.groq import GroqClient
from backend.modules.legal_intelligence.compliance.llm.guard import check
from backend.modules.legal_intelligence.compliance.llm.ollama import OllamaClient
from backend.modules.legal_intelligence.compliance.config import PROVIDERS


def get_client(config) -> LLMClient:
    check(config)
    if config.provider == "fake":
        return FakeClient(model=config.model)
    if config.provider == "groq":
        return GroqClient(config)
    if config.provider in ("ollama_local", "ollama_remote"):
        return OllamaClient(config)
    raise LLMError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}; got {config.provider!r}", "config")
