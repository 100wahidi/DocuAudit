import json
import logging
from typing import Optional
from modules.core.LlmProvider import GroqProvider


logger = logging.getLogger(__name__)



class GenerationService:
    def __init__(
        self,
        Client: GroqProvider,
        chunks,
    ):
        self.client:GroqProvider = Client

    async def generate_cv(
        self,
        username: str,
        chunks
    ) -> str:


        return ""