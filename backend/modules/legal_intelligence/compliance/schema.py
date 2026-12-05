"""The one JSON object the model is allowed to return.

quote is the first property so the model copies the words before it judges them.
Every object sets additionalProperties to false and lists every property in required,
which is what Groq strict json_schema demands.
"""

OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings"],
    "properties": {
        "findings": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["quote", "section_key", "verdict", "explanation"],
                "properties": {
                    "quote": {"type": "string", "minLength": 10, "maxLength": 600},
                    "section_key": {"type": "string", "maxLength": 120},
                    "verdict": {"type": "string", "enum": ["conflicts", "compliant", "needs_review"]},
                    "explanation": {"type": "string", "maxLength": 400},
                },
            },
        },
    },
}


def ollama_format() -> dict:
    """Value of Ollama's `format` field: the schema itself."""
    return OUTPUT_SCHEMA


def groq_response_format() -> dict:
    """Value of Groq's `response_format` field: strict json_schema around the same schema."""
    return {
        "type": "json_schema",
        "json_schema": {"name": "clause_findings", "strict": True, "schema": OUTPUT_SCHEMA},
    }
