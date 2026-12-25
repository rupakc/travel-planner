from ..services import layover_details
from .base_agent import BaseAgent
from .loader import load_agent_definition


class LayoverDetailsAgent(BaseAgent):
    """Honest, source-grounded guidance for one airport layover.

    Sibling of :class:`LayoverAgent` (the excursion optimizer): this one feeds
    the Layover Details modal. Retrieval and the honesty guarantees live in
    ``services/layover_details.py``; this agent only builds the prompt and
    parses the model's JSON through ``BaseAgent`` (core/llm, llm_usage,
    concurrency, retries, spend-cap → ai_limit, locale)."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "layover_details"))

    async def run(self, body) -> dict:
        airport = layover_details.resolve_airport(
            body.airport_code,
            getattr(body, "airport_name", None),
            getattr(body, "city", None),
            getattr(body, "country", None),
        )
        # Real retrieval first (best-effort, never raises); the agent only ever
        # states airport-specific facts that appear here, and the sources the
        # modal shows are assembled from this, never from the model.
        sources, reference_text = await layover_details.gather_sources(airport)
        prompt = layover_details.build_prompt(airport, body, reference_text)
        locale = getattr(body, "locale", None)
        result = await self.execute(prompt, locale=locale)
        return layover_details.finalize(result, airport, body, sources, reference_text)
