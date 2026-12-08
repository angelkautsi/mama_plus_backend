import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai.errors import APIError

from backend.ai.chatbot import generate_chat_reply
from backend.ai.gemini_client import fast_gemini_http_options
from backend.ai.knowledge_base import (
    EMBEDDING_DIMENSIONS,
    KnowledgeBase,
    RetrievedChunk,
    _gemini_embed,
)
from backend.ai.preprocessing import chunk_text
from backend.schemas.chatbot import ChatRequest


def test_embedder(texts: list[str], task_type: str) -> list[list[float]]:
    vectors = []
    for text in texts:
        normalized = text.lower()
        vector = [0.0] * EMBEDDING_DIMENSIONS
        vector[0 if "iron" in normalized or "anemia" in normalized else 1] = 1.0
        vectors.append(vector)
    return vectors


class KnowledgeBaseTests(unittest.TestCase):
    def test_query_embedding_503_falls_back_to_local_text_retrieval(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "iron.txt").write_text(
                "Iron supplements support healthy blood during pregnancy.",
                encoding="utf-8",
            )
            index_path = directory / "index.sqlite3"
            indexed = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=test_embedder,
            )
            indexed.index_documents()

            def unavailable_embedder(
                texts: list[str], task_type: str
            ) -> list[list[float]]:
                raise APIError(
                    503,
                    {"error": {"code": 503, "status": "UNAVAILABLE"}},
                )

            searcher = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=unavailable_embedder,
            )
            with patch(
                "backend.ai.knowledge_base._query_embedding_retry_until",
                0.0,
            ):
                results = searcher.search("iron supplements in pregnancy", top_k=1)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "iron.txt")

    def test_index_keeps_completed_documents_when_a_later_embed_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "a.txt").write_text("First document content.", encoding="utf-8")
            (directory / "b.txt").write_text("Second document content.", encoding="utf-8")
            calls = 0

            def failing_embedder(
                texts: list[str], task_type: str
            ) -> list[list[float]]:
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise RuntimeError("Simulated embedding service interruption")
                return test_embedder(texts, task_type)

            index_path = directory / "index.sqlite3"
            knowledge_base = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=failing_embedder,
            )
            with self.assertRaisesRegex(RuntimeError, "interruption"):
                knowledge_base.index_documents()

            import sqlite3
            from contextlib import closing

            with closing(sqlite3.connect(index_path)) as connection:
                indexed_sources = {
                    row[0]
                    for row in connection.execute("SELECT source FROM knowledge_files")
                }

        self.assertEqual(indexed_sources, {"a.txt"})

    def test_gemini_embed_uses_retrieval_task_and_embedding_model(self) -> None:
        embedding_values = [0.1] * EMBEDDING_DIMENSIONS
        embed_content = Mock(
            return_value=SimpleNamespace(
                embeddings=[SimpleNamespace(values=embedding_values)]
            )
        )
        fake_client = SimpleNamespace(
            models=SimpleNamespace(embed_content=embed_content)
        )

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("backend.ai.knowledge_base.load_dotenv"),
            patch("backend.ai.knowledge_base.genai.Client", return_value=fake_client),
        ):
            result = _gemini_embed(["A document passage"], "RETRIEVAL_DOCUMENT")

        self.assertEqual(result, [embedding_values])
        self.assertEqual(embed_content.call_args.kwargs["model"], "gemini-embedding-001")
        self.assertEqual(
            embed_content.call_args.kwargs["config"],
            {
                "task_type": "RETRIEVAL_DOCUMENT",
                "output_dimensionality": EMBEDDING_DIMENSIONS,
            },
        )

    def test_search_uses_semantic_embeddings_and_persists_vectors(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "iron.txt").write_text(
                "Iron supplements support healthy blood during pregnancy.",
                encoding="utf-8",
            )
            (directory / "newborn.txt").write_text(
                "Newborn care includes keeping the baby warm.",
                encoding="utf-8",
            )
            embedding_calls: list[tuple[list[str], str]] = []

            def embedder(texts: list[str], task_type: str) -> list[list[float]]:
                embedding_calls.append((texts, task_type))
                return test_embedder(texts, task_type)

            index_path = directory / "index.sqlite3"
            knowledge_base = KnowledgeBase(
                directory, index_path=index_path, embedder=embedder
            )
            self.assertEqual(knowledge_base.index_documents(), 2)
            results = knowledge_base.search("anemia prevention", top_k=1)
            self.assertEqual(len(embedding_calls), 3)

            second_instance = KnowledgeBase(
                directory, index_path=index_path, embedder=embedder
            )
            persisted_results = second_instance.search("anemia prevention", top_k=1)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "iron.txt")
        self.assertEqual(results[0].page_number, 1)
        self.assertGreaterEqual(results[0].score, 0.99)
        self.assertEqual(persisted_results, results)
        self.assertEqual(len(embedding_calls), 4)
        self.assertEqual(embedding_calls[0][1], "RETRIEVAL_DOCUMENT")
        self.assertEqual(embedding_calls[1][1], "RETRIEVAL_DOCUMENT")
        self.assertEqual(embedding_calls[2][1], "RETRIEVAL_QUERY")

    def test_search_uses_local_text_retrieval_when_embedding_quota_is_exhausted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "iron.txt").write_text(
                "Iron supplements support healthy blood during pregnancy.",
                encoding="utf-8",
            )
            index_path = directory / "index.sqlite3"
            indexed = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=test_embedder,
            )
            indexed.index_documents()

            def quota_exhausted(
                texts: list[str], task_type: str
            ) -> list[list[float]]:
                raise APIError(
                    429,
                    {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}},
                )

            searcher = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=quota_exhausted,
            )
            with patch(
                "backend.ai.knowledge_base._query_embedding_retry_until",
                0.0,
            ):
                results = searcher.search("iron supplements in pregnancy", top_k=1)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "iron.txt")

    def test_search_local_uses_persisted_index_without_embedding(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "iron.txt").write_text(
                "Iron supplements support healthy blood during pregnancy.",
                encoding="utf-8",
            )
            index_path = directory / "index.sqlite3"
            KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=test_embedder,
            ).index_documents()
            embedder = Mock()
            offline_searcher = KnowledgeBase(
                directory,
                index_path=index_path,
                embedder=embedder,
            )

            results = offline_searcher.search_local(
                "iron supplements during pregnancy",
                top_k=1,
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "iron.txt")
        embedder.assert_not_called()

    def test_search_does_not_index_documents_during_chat_requests(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "iron.txt").write_text(
                "Iron supplements support healthy blood.",
                encoding="utf-8",
            )
            embedder = Mock()
            knowledge_base = KnowledgeBase(
                directory,
                index_path=directory / "index.sqlite3",
                embedder=embedder,
            )

            results = knowledge_base.search("iron supplements")

        self.assertEqual(results, [])
        embedder.assert_not_called()

    def test_index_refreshes_changed_and_removed_documents(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source = directory / "iron.txt"
            source.write_text("Iron supplements support healthy blood.", encoding="utf-8")
            (directory / "newborn.txt").write_text(
                "Newborn care keeps the baby warm.", encoding="utf-8"
            )
            knowledge_base = KnowledgeBase(
                directory,
                index_path=directory / "index.sqlite3",
                embedder=test_embedder,
            )

            self.assertEqual(knowledge_base.index_documents(), 2)
            source.write_text("Newborn care keeps the baby warm.", encoding="utf-8")
            self.assertEqual(knowledge_base.index_documents(), 1)
            source.unlink()
            self.assertEqual(knowledge_base.index_documents(), 0)
            results = knowledge_base.search("baby warmth", top_k=1)

        self.assertEqual(results[0].source, "newborn.txt")

    def test_chunk_text_keeps_overlapping_context(self) -> None:
        chunks = chunk_text("one two three four five six", chunk_size=15, overlap=5)

        self.assertGreaterEqual(len(chunks), 2)
        for earlier, later in zip(chunks, chunks[1:]):
            self.assertTrue(set(earlier.split()) & set(later.split()))


class ChatbotTests(unittest.TestCase):
    def setUp(self) -> None:
        retry_patcher = patch(
            "backend.ai.chatbot._chat_provider_retry_until",
            0.0,
        )
        retry_patcher.start()
        self.addCleanup(retry_patcher.stop)

    def _local_reply(
        self,
        message: str,
        context: dict[str, object] | None = None,
    ):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("backend.ai.chatbot.knowledge_base.search_local", return_value=[]),
        ):
            return generate_chat_reply(
                ChatRequest(message=message, context=context)
            )

    def test_simple_greeting_gets_a_warm_reply_without_gemini(self) -> None:
        request = ChatRequest(message="Hi!")

        with (
            patch.dict(os.environ, {}, clear=True),
            patch("backend.ai.chatbot.knowledge_base.search") as search,
            patch("backend.ai.chatbot.genai.Client") as client,
        ):
            result = generate_chat_reply(request)

        self.assertIn("Hey there, mama!", result.reply)
        self.assertIn("How are we feeling today?", result.reply)
        self.assertIn("How can I help you right now?", result.reply)
        self.assertEqual(result.urgency, "routine")
        search.assert_not_called()
        client.assert_not_called()

    def test_greeting_with_a_danger_sign_still_gets_urgent_guidance(self) -> None:
        request = ChatRequest(message="Hi, I'm bleeding")

        with (
            patch.dict(os.environ, {}, clear=True),
            patch("backend.ai.chatbot.knowledge_base.search") as search,
            patch("backend.ai.chatbot.genai.Client") as client,
        ):
            result = generate_chat_reply(request)

        self.assertEqual(result.urgency, "urgent")
        self.assertIn("Do not wait for an AI response", result.reply)
        search.assert_not_called()
        client.assert_not_called()

    def test_red_flag_gets_immediate_guidance_without_gemini(self) -> None:
        request = ChatRequest(message="I have vaginal bleeding")

        with (
            patch.dict(os.environ, {}, clear=True),
            patch("backend.ai.chatbot.knowledge_base.search") as search,
            patch("backend.ai.chatbot.genai.Client") as client,
        ):
            result = generate_chat_reply(request)

        self.assertEqual(result.urgency, "urgent")
        self.assertIn("Do not wait for an AI response", result.reply)
        search.assert_not_called()
        client.assert_not_called()

    def test_decreased_baby_movement_gets_urgent_guidance(self) -> None:
        result = self._local_reply("My baby is moving less than usual today")

        self.assertEqual(result.urgency, "urgent")
        self.assertIn("Do not wait for an AI response", result.reply)

    def test_chat_sends_retrieved_context_and_marks_red_flags_urgent(self) -> None:
        retrieved = RetrievedChunk(
            source="maternal-care.pdf",
            page_number=3,
            text="Seek care promptly for vaginal bleeding.",
            score=1.0,
        )
        generate_content = Mock(
            return_value=SimpleNamespace(
                text=json.dumps(
                    {
                        "reply": "Please contact your nurse.",
                        "urgency": "routine",
                        "sources": ["S1"],
                    }
                )
            )
        )
        fake_client = SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content)
        )
        request = ChatRequest(
            message="How should I prepare for my next visit?",
            context={"gestationWeek": 20},
            history=[
                {"role": "user", "text": f"Earlier question {index}"}
                if index % 2 == 0
                else {"role": "model", "text": f"Earlier answer {index}"}
                for index in range(7)
            ],
        )

        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "test-key",
                    "GEMINI_MODEL": "gemini-3.8-flash",
                    "GEMINI_FALLBACK_MODEL": "gemini-3.6-flash",
                },
            ),
            patch("backend.ai.chatbot.knowledge_base.search", return_value=[retrieved]),
            patch("backend.ai.chatbot.genai.Client", return_value=fake_client),
        ):
            result = generate_chat_reply(request)

        prompt = generate_content.call_args.kwargs["contents"][-1]["parts"][0]["text"]
        self.assertIn("Source: maternal-care.pdf, page 3", prompt)
        self.assertIn("Seek care promptly for vaginal bleeding.", prompt)
        self.assertIn("[S1] Source: maternal-care.pdf, page 3", prompt)
        contents = generate_content.call_args.kwargs["contents"]
        self.assertEqual(len(contents), len(request.history) + 1)
        self.assertEqual(
            contents[0]["parts"][0]["text"],
            "Earlier question 0",
        )
        self.assertEqual(result.urgency, "routine")
        self.assertEqual(
            result.sources[0].model_dump(),
            {
                "source": "maternal-care.pdf",
                "page_number": 3,
                "kind": "page",
                "url": None,
            },
        )
        self.assertEqual(
            generate_content.call_args.kwargs["model"],
            "gemini-3.8-flash",
        )
        self.assertEqual(
            generate_content.call_args.kwargs["config"]["thinking_config"],
            {"thinking_level": "LOW"},
        )

    def test_chat_uses_local_reply_when_gemini_is_overloaded(self) -> None:
        request = ChatRequest(message="What food should I eat during pregnancy?")
        generate_content = Mock(
            side_effect=APIError(
                503,
                {"error": {"code": 503, "status": "UNAVAILABLE"}},
            )
        )
        fake_client = SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content)
        )

        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "test-key",
                    "GEMINI_MODEL": "gemini-3.8-flash",
                    "GEMINI_FALLBACK_MODEL": "gemini-3.6-flash",
                },
            ),
            patch("backend.ai.chatbot.knowledge_base.search", return_value=[]),
            patch("backend.ai.chatbot.knowledge_base.search_local", return_value=[]),
            patch("backend.ai.chatbot.genai.Client", return_value=fake_client),
        ):
            result = generate_chat_reply(request)
            second_result = generate_chat_reply(request)

        self.assertIn("local maternal guide", result.reply)
        self.assertIn("local maternal guide", second_result.reply)
        generate_content.assert_called_once()

    def test_chat_accepts_plain_text_when_gemini_ignores_json_schema(self) -> None:
        request = ChatRequest(message="How can I prepare for my next visit?")
        plain_reply = "Write down your questions and bring them to your next visit."
        generate_content = Mock(
            return_value=SimpleNamespace(text=plain_reply)
        )
        fake_client = SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content)
        )

        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "test-key",
                    "GEMINI_MODEL": "gemini-3.8-flash",
                    "GEMINI_FALLBACK_MODEL": "gemini-3.6-flash",
                },
            ),
            patch("backend.ai.chatbot.knowledge_base.search", return_value=[]),
            patch("backend.ai.chatbot.genai.Client", return_value=fake_client),
        ):
            result = generate_chat_reply(request)

        self.assertEqual(result.reply, plain_reply)
        self.assertEqual(result.sources, [])
        generate_content.assert_called_once()

    def test_unusable_primary_and_fallback_responses_return_a_local_reply(self) -> None:
        request = ChatRequest(message="I miss my family today")
        generate_content = Mock(
            side_effect=[
                SimpleNamespace(text='{"reply":'),
                SimpleNamespace(text=""),
            ]
        )
        fake_client = SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content)
        )

        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "test-key",
                    "GEMINI_MODEL": "gemini-3.8-flash",
                    "GEMINI_FALLBACK_MODEL": "gemini-3.6-flash",
                },
            ),
            patch("backend.ai.chatbot.knowledge_base.search", return_value=[]),
            patch("backend.ai.chatbot.genai.Client", return_value=fake_client),
        ):
            result = generate_chat_reply(request)

        self.assertIn("I'm listening, mama.", result.reply)
        self.assertIn("I miss my family today", result.reply)
        self.assertEqual(result.urgency, "routine")
        self.assertEqual(
            [call.kwargs["model"] for call in generate_content.call_args_list],
            ["gemini-3.8-flash", "gemini-3.6-flash"],
        )

    def test_gemini_requests_use_a_short_bounded_retry(self) -> None:
        retry_options = fast_gemini_http_options().retry_options

        self.assertIsNotNone(retry_options)
        self.assertEqual(retry_options.attempts, 2)
        self.assertEqual(retry_options.initial_delay, 0.15)
        self.assertEqual(retry_options.max_delay, 0.3)
        self.assertEqual(retry_options.http_status_codes, [429, 503])

    def test_chat_works_locally_without_a_gemini_api_key(self) -> None:
        with patch("backend.ai.chatbot.genai.Client") as client:
            result = self._local_reply("What do iron supplements support?")

        self.assertIn("Iron-rich options include beans", result.reply)
        self.assertIn("nauseated or constipated", result.reply)
        self.assertEqual(result.sources[0].kind, "website")
        self.assertTrue(result.sources[0].url.startswith("https://"))
        client.assert_not_called()

    def test_local_guidance_answers_when_baby_movement_starts(self) -> None:
        result = self._local_reply(
            "when will i start to fell my baby kicking?"
        )

        self.assertIn("between 16 and 24 weeks", result.reply)
        self.assertIn("by 24 weeks", result.reply)
        self.assertEqual(result.sources[0].source, "NHS: Your baby's movements")

    def test_local_guidance_uses_context_for_weekly_body_changes(self) -> None:
        result = self._local_reply(
            "what should i expect from my body this week",
            context={"gestationWeek": 23},
        )
        result_from_week_statement = self._local_reply(
            "i am 23 weeks along. what changes will i experience",
            context={"gestationWeek": 23},
        )

        self.assertIn("At 23 weeks", result.reply)
        self.assertIn("backache", result.reply)
        self.assertIn("constipation", result.reply)
        self.assertEqual(len(result.sources), 2)
        self.assertIn("At 23 weeks", result_from_week_statement.reply)

    def test_local_guidance_handles_pelvic_heaviness_cautiously(self) -> None:
        result = self._local_reply(
            "Is lower pelvic heaviness normal at Week 23?"
        )

        self.assertIn("can't confirm it's normal", result.reply)
        self.assertIn("regular tightenings or cramps", result.reply)
        self.assertEqual(len(result.sources), 2)

    def test_local_guidance_explains_braxton_hicks_vs_labour(self) -> None:
        result = self._local_reply(
            "What are the distinct differences between Braxton-Hicks and true labor?"
        )

        self.assertIn("irregular tightenings", result.reply)
        self.assertIn("longer, stronger and closer together", result.reply)
        self.assertIn("under 37 weeks", result.reply)

    def test_local_guidance_helps_prepare_for_anc_visit(self) -> None:
        result = self._local_reply(
            "What questions should I ask Nurse Grace at my next ANC visit?"
        )

        self.assertIn("jot down your questions, symptoms", result.reply)
        self.assertIn("test results", result.reply)
