import json
import re
from xml.sax.saxutils import escape
from modules.core.LlmProvider import GroqProvider
from modules.generation.schema import Citation, GroundedAnswer
from modules.generation.prompts import DEFAULT_SYSTEM_PROMPT

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


class GenerationService:
    def __init__(
        self,
        provider: GroqProvider,
        *,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        self.provider = provider
        self.system_prompt = system_prompt

    def format_retrieval_xml(self, chunks: list[Citation]) -> str:
        """Serialize retrieved chunks into escaped XML blocks."""
        if not chunks:
            return "<retrieved_context />"

        ordered = sorted(
            chunks,
            key=lambda c: (
                -(c.score if c.score is not None else float("-inf")),
                c.document_name,
                c.page_num,
                c.idx,
            ),
        )
        blocks: list[str] = []
        for rank, chunk in enumerate(ordered, start=1):
            doc_attr = escape(chunk.document_name, {'"': "&quot;"})
            score_attr = (
                f' score="{chunk.score:.6f}"' if chunk.score is not None else ""
            )
            body = escape(chunk.quote)
            blocks.append(
                f'  <source rank="{rank}" doc="{doc_attr}" '
                f'page="{chunk.page_num}" idx="{chunk.idx}"{score_attr}>\n'
                f"    {body}\n"
                f"  </source>"
            )
        return "<retrieved_context>\n" + "\n".join(blocks) + "\n</retrieved_context>"

    def build_user_prompt(self, question: str, chunks: list[Citation]) -> str:
        xml_context = self.format_retrieval_xml(chunks)
        escaped_question = escape(question)
        return (
            f"{xml_context}\n\n"
            f"<question>\n{escaped_question}\n</question>"
        )

    def generate_answer(
        self,
        question: str,
        chunks: list[Citation],
        *,
        model: str | None = None,
        system_prompt: str | None = None,
    ) -> GroundedAnswer:
        if not chunks:
            return GroundedAnswer(
                abstained=True,
                answer="No retrieved context was available to answer the question.",
                citations=[],
                model_used=getattr(self.provider, "model", None),
            )

        allowed_keys = {
            (c.document_name, c.page_num, c.idx) for c in chunks
        }
        prompt = self.build_user_prompt(question, chunks)
        raw_output = self.provider.generate(
            system_prompt or self.system_prompt,
            prompt,
            model=model,
        )

        payload = self._parse_json_payload(raw_output)
        raw_citations = payload.get("citations") or []

        verified_citations: list[Citation] = []
        dropped = 0
        for item in raw_citations:
            try:
                cit = Citation.model_validate(item)
            except Exception:
                dropped += 1
                continue
            if (cit.document_name, cit.page_num, cit.idx) in allowed_keys:
                verified_citations.append(cit)
            else:
                dropped += 1

        abstained = bool(payload.get("abstained", False))
        answer_text = str(payload.get("answer") or "").strip()

        if not abstained and not verified_citations:
            abstained = True
            if not answer_text:
                answer_text = (
                    "Insufficient verified citations in retrieved chunks to answer."
                )

        return GroundedAnswer(
            abstained=abstained,
            answer=answer_text,
            citations=verified_citations,
            unverified_citations_dropped=dropped,
            model_used=getattr(self.provider, "model", None),
        )

    @staticmethod
    def _parse_json_payload(raw_text: str) -> dict:
        cleaned = _FENCE_RE.sub("", raw_text.strip()).strip()
        try:
            data = json.loads(cleaned)
            return data if isinstance(data, dict) else {"answer": cleaned}
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    data = json.loads(cleaned[start : end + 1])
                    if isinstance(data, dict):
                        return data
                except json.JSONDecodeError:
                    pass
            return {"abstained": True, "answer": cleaned, "citations": []}