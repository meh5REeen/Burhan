"""Judge settings. No secrets live here: API keys and remote URLs are read by the client at call time."""
import os
from dataclasses import dataclass

PROVIDERS = ("groq", "ollama_remote", "ollama_local", "fake")

# field, env var, how to read a set value. Unset vars keep the dataclass default.
_INTS = (
    ("top_n", "JUDGE_TOP_N"),
    ("search_limit", "JUDGE_SEARCH_LIMIT"),
    ("context_tokens", "JUDGE_CONTEXT_TOKENS"),
    ("per_section_tokens", "JUDGE_PER_SECTION_TOKENS"),
    ("token_margin", "JUDGE_TOKEN_MARGIN"),
    ("timeout_s", "JUDGE_TIMEOUT_S"),
    ("num_ctx", "JUDGE_NUM_CTX"),
    ("num_predict", "JUDGE_NUM_PREDICT"),
    ("seed", "JUDGE_SEED"),
)
_FLOATS = (
    ("min_cosine", "JUDGE_MIN_COSINE"),
    ("weak_cosine", "JUDGE_WEAK_COSINE"),
    ("temperature", "JUDGE_TEMPERATURE"),
)
_FLOATS += (("heading_weight", "JUDGE_HEADING_WEIGHT"), ("topic_weight", "JUDGE_TOPIC_WEIGHT"))
# Recall switches (clause retrieval). Set to "1" to turn on.
_BOOLS = (
    ("boost_category", "JUDGE_BOOST_CATEGORY"),
    ("heading_search", "JUDGE_HEADING_SEARCH"),
    ("focus_query", "JUDGE_FOCUS_QUERY"),
    ("topic_map", "JUDGE_TOPIC_MAP"),
)
_STRINGS = (
    ("model", "LLM_MODEL"),
    ("keep_alive", "JUDGE_KEEP_ALIVE"),
    ("cache_dir", "JUDGE_CACHE_DIR"),
)


def _as_int(env: str, raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{env} must be an integer") from None


def _as_float(env: str, raw: str) -> float:
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{env} must be a number") from None


@dataclass(frozen=True)
class JudgeConfig:
    provider: str = "fake"
    model: str = ""
    allow_external: bool = False
    top_n: int = 6                  # candidates shown
    search_limit: int = 20          # rows asked of the database
    min_cosine: float = 0.56        # highest 0.01 cut that still keeps every retrieved find-row (scripts/tune_clause_threshold.py)
    weak_cosine: float = 0.62
    context_tokens: int = 2600
    per_section_tokens: int = 900
    token_margin: int = 64
    timeout_s: int = 180
    num_ctx: int = 8192
    num_predict: int = 700
    seed: int = 7
    temperature: float = 0.0
    keep_alive: str = "30m"
    cache_dir: str = "data/clause_cache"
    boost_category: bool = False    # also search the Acts that usually govern this contract type (recall.py)
    heading_search: bool = False    # also rank sections by how close their HEADING is to the clause (migration 009)
    focus_query: bool = False       # also search a shortened version of the clause (focus.py)
    heading_weight: float = 1.0     # fusion weight of the heading list when heading_search is on
    topic_map: bool = False         # also add the sections the clause-topic map names (topics.py)
    topic_weight: float = 1.0       # fusion weight of the topic-map list when topic_map is on

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS:
            raise ValueError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}; got {self.provider!r}")

    @staticmethod
    def from_env(**overrides: object) -> "JudgeConfig":
        """Build a config from the environment. LLM_PROVIDER, LLM_MODEL, ALLOW_EXTERNAL_LLM, and JUDGE_*.

        ALLOW_EXTERNAL_LLM enables external providers only when it is the literal "1".
        A key passed in overrides wins over the environment. Secrets are not read.
        """
        values: dict[str, object] = {}
        provider = overrides.pop("provider", None)
        if provider is None:
            provider = os.environ.get("LLM_PROVIDER", "fake")
        values["provider"] = provider
        allow = overrides.pop("allow_external", None)
        if allow is None:
            allow = os.environ.get("ALLOW_EXTERNAL_LLM") == "1"
        values["allow_external"] = allow
        for name, env in _STRINGS:
            values[name] = overrides.pop(name) if name in overrides else os.environ.get(env, getattr(JudgeConfig, name))
        for name, env in _INTS:
            if name in overrides:
                values[name] = overrides.pop(name)
            else:
                raw = os.environ.get(env)
                values[name] = getattr(JudgeConfig, name) if raw is None else _as_int(env, raw)
        for name, env in _FLOATS:
            if name in overrides:
                values[name] = overrides.pop(name)
            else:
                raw = os.environ.get(env)
                values[name] = getattr(JudgeConfig, name) if raw is None else _as_float(env, raw)
        for name, env in _BOOLS:
            if name in overrides:
                values[name] = bool(overrides.pop(name))
            else:
                raw = os.environ.get(env)
                values[name] = getattr(JudgeConfig, name) if raw is None else raw == "1"
        if overrides:
            raise TypeError(f"unknown JudgeConfig field: {', '.join(sorted(str(k) for k in overrides))}")
        return JudgeConfig(**values)  # type: ignore[arg-type]
