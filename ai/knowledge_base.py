import argparse
import json
import logging
import math
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from dotenv import load_dotenv
from google import genai
from google.genai.errors import APIError
from pypdf.errors import PdfReadError

from backend.ai.gemini_client import fast_gemini_http_options
from backend.ai.preprocessing import chunk_text, extract_pages

logger = logging.getLogger(__name__)

DEFAULT_KNOWLEDGE_BASE = Path(__file__).resolve().parents[1] / "knowledge-base"
DEFAULT_INDEX_PATH = Path(__file__).resolve().parents[1] / ".rag-index.sqlite3"
BACKEND_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
SUPPORTED_EXTENSIONS = {".pdf", ".pptx", ".txt", ".md"}
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768
EMBEDDING_BATCH_SIZE = 64
MIN_SIMILARITY_SCORE = 0.3
DOCUMENT_EMBED_MIN_INTERVAL_SECONDS = 1.0
_document_embed_lock = threading.Lock()
_last_document_embed_at = 0.0
_query_embedding_retry_until = 0.0


def _retry_delay_seconds(error: APIError) -> float | None:
    if not isinstance(error.details, dict):
        return None
    error_data = error.details.get("error", {})
    for detail in error_data.get("details", []):
        if detail.get("@type", "").endswith("RetryInfo"):
            retry_text = detail.get("retryDelay", "")
            if retry_text.endswith("s"):
                try:
                    return float(retry_text[:-1])
                except ValueError:
                    return None
    return None


class KnowledgeBaseError(RuntimeError):
    pass


@dataclass(frozen=True)
class RetrievedChunk:
    source: str
    page_number: int
    text: str
    score: float


Embedder = Callable[[list[str], str], list[list[float]]]


def _gemini_embed(texts: list[str], task_type: str) -> list[list[float]]:
    global _last_document_embed_at
    load_dotenv(BACKEND_ENV_FILE)
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise KnowledgeBaseError(
            "Gemini is not configured. Set GEMINI_API_KEY in backend/.env."
        )

    client = genai.Client(
        api_key=api_key,
        http_options=fast_gemini_http_options(),
    )
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + EMBEDDING_BATCH_SIZE]
        if task_type == "RETRIEVAL_DOCUMENT":
            with _document_embed_lock:
                wait = DOCUMENT_EMBED_MIN_INTERVAL_SECONDS - (
                    time.monotonic() - _last_document_embed_at
                )
                if wait > 0:
                    time.sleep(wait)
                _last_document_embed_at = time.monotonic()
        for attempt in range(3):
            try:
                response = client.models.embed_content(
                    model=os.getenv("GEMINI_EMBEDDING_MODEL", EMBEDDING_MODEL),
                    contents=batch,
                    config={
                        "task_type": task_type,
                        "output_dimensionality": EMBEDDING_DIMENSIONS,
                    },
                )
                break
            except APIError as error:
                if (
                    error.code != 429
                    or attempt == 2
                    or task_type != "RETRIEVAL_DOCUMENT"
                ):
                    raise
                retry_delay = _retry_delay_seconds(error) or 60.0
                if retry_delay > 300:
                    raise
                logger.warning(
                    "Gemini embedding quota reached; retrying in %.0f seconds.",
                    retry_delay,
                )
                time.sleep(retry_delay)
        if response.embeddings is None:
            raise KnowledgeBaseError("Gemini returned no document embeddings.")
        embeddings.extend(
            [list(embedding.values or []) for embedding in response.embeddings]
        )

    if len(embeddings) != len(texts):
        raise KnowledgeBaseError(
            "Gemini returned a different number of embeddings than requested."
        )
    return embeddings


def _validate_embeddings(
    embeddings: list[list[float]], expected_count: int
) -> None:
    if len(embeddings) != expected_count:
        raise KnowledgeBaseError(
            "The embedding provider returned an unexpected number of vectors."
        )
    for embedding in embeddings:
        if len(embedding) != EMBEDDING_DIMENSIONS:
            raise KnowledgeBaseError(
                f"Expected {EMBEDDING_DIMENSIONS}-dimension embeddings."
            )
        if not all(math.isfinite(value) for value in embedding):
            raise KnowledgeBaseError("An embedding contains a non-finite value.")
        if not any(embedding):
            raise KnowledgeBaseError("The embedding provider returned an empty vector.")


def _cosine_similarity(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    if len(left) != len(right):
        return -1.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return -1.0
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


class KnowledgeBase:
    def __init__(
        self,
        directory: Path = DEFAULT_KNOWLEDGE_BASE,
        index_path: Path = DEFAULT_INDEX_PATH,
        embedder: Embedder = _gemini_embed,
    ) -> None:
        self.directory = directory
        self.index_path = index_path
        self._embed = embedder
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.index_path, timeout=30)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS knowledge_files (
                source TEXT PRIMARY KEY,
                size INTEGER NOT NULL,
                modified_ns INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                id INTEGER PRIMARY KEY,
                source TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                text TEXT NOT NULL,
                embedding TEXT NOT NULL,
                UNIQUE(source, page_number, chunk_index)
            );
            CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_source
                ON knowledge_chunks(source);
            CREATE TABLE IF NOT EXISTS knowledge_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        return connection

    def _get_files(self) -> dict[str, tuple[Path, int, int]]:
        if not self.directory.is_dir():
            raise KnowledgeBaseError(
                f"Knowledge-base directory does not exist: {self.directory}"
            )
        files = {
            str(path.relative_to(self.directory)): (
                path,
                path.stat().st_size,
                path.stat().st_mtime_ns,
            )
            for path in sorted(self.directory.rglob("*"))
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        }
        if not files:
            raise KnowledgeBaseError(
                f"No supported documents found in {self.directory}"
            )
        return files

    def _embedding_model(self) -> str:
        load_dotenv(BACKEND_ENV_FILE)
        return os.getenv("GEMINI_EMBEDDING_MODEL", EMBEDDING_MODEL)

    def index_documents(self, rebuild: bool = False) -> int:
        files = self._get_files()
        indexed_count = 0

        with (
            self._lock,
            closing(self._connect()) as connection,
        ):
            previous_model = connection.execute(
                "SELECT value FROM knowledge_metadata WHERE key = 'embedding_model'"
            ).fetchone()
            current_model = self._embedding_model()
            model_changed = previous_model and previous_model[0] != current_model
            if rebuild or model_changed:
                connection.execute("DELETE FROM knowledge_chunks")
                connection.execute("DELETE FROM knowledge_files")

            indexed_sources = {
                row[0]: (row[1], row[2])
                for row in connection.execute(
                    "SELECT source, size, modified_ns FROM knowledge_files"
                )
            }
            for source in indexed_sources.keys() - files.keys():
                connection.execute(
                    "DELETE FROM knowledge_chunks WHERE source = ?", (source,)
                )
                connection.execute(
                    "DELETE FROM knowledge_files WHERE source = ?", (source,)
                )
            connection.commit()

            for source, (path, size, modified_ns) in files.items():
                if indexed_sources.get(source) == (size, modified_ns):
                    continue
                try:
                    pages = extract_pages(path)
                except (
                    BadZipFile,
                    KeyError,
                    OSError,
                    ParseError,
                    PdfReadError,
                    ValueError,
                ) as error:
                    logger.warning(
                        "Could not read knowledge-base document %s: %s", source, error
                    )
                    connection.execute(
                        "DELETE FROM knowledge_chunks WHERE source = ?", (source,)
                    )
                    connection.execute(
                        "DELETE FROM knowledge_files WHERE source = ?", (source,)
                    )
                    continue

                page_chunks = [
                    (page_number, chunk_index, text)
                    for page_number, page_text in pages
                    for chunk_index, text in enumerate(chunk_text(page_text))
                    if text.strip()
                ]
                embeddings: list[list[float]] = []
                for start in range(0, len(page_chunks), EMBEDDING_BATCH_SIZE):
                    batch = page_chunks[start : start + EMBEDDING_BATCH_SIZE]
                    embeddings.extend(
                        self._embed(
                            [text for _, _, text in batch],
                            "RETRIEVAL_DOCUMENT",
                        )
                    )
                _validate_embeddings(embeddings, len(page_chunks))

                connection.execute(
                    "DELETE FROM knowledge_chunks WHERE source = ?", (source,)
                )
                connection.execute(
                    "DELETE FROM knowledge_files WHERE source = ?", (source,)
                )
                connection.executemany(
                    """
                    INSERT INTO knowledge_chunks
                        (source, page_number, chunk_index, text, embedding)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            source,
                            page_number,
                            chunk_index,
                            text,
                            json.dumps(embedding, separators=(",", ":")),
                        )
                        for (page_number, chunk_index, text), embedding
                        in zip(page_chunks, embeddings)
                    ],
                )
                connection.execute(
                    """
                    INSERT INTO knowledge_files (source, size, modified_ns)
                    VALUES (?, ?, ?)
                    """,
                    (source, size, modified_ns),
                )
                connection.commit()
                indexed_count += len(page_chunks)

            connection.execute(
                """
                INSERT INTO knowledge_metadata (key, value)
                VALUES ('embedding_model', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (current_model,),
            )
            connection.commit()

            total_chunks = connection.execute(
                "SELECT COUNT(*) FROM knowledge_chunks"
            ).fetchone()[0]
            if total_chunks == 0:
                raise KnowledgeBaseError(
                    f"No readable text found in {self.directory}"
                )

        return indexed_count

    def search(self, query: str, top_k: int = 5) -> list[RetrievedChunk]:
        global _query_embedding_retry_until
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not query.strip():
            return []

        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT source, page_number, text, embedding
                FROM knowledge_chunks
                """
            ).fetchall()
        if not rows:
            return []

        if time.monotonic() < _query_embedding_retry_until:
            return self._lexical_search(query, rows, top_k)

        try:
            query_embeddings = self._embed([query], "RETRIEVAL_QUERY")
        except APIError as error:
            if error.code not in (429, 503):
                raise
            _query_embedding_retry_until = time.monotonic() + (
                _retry_delay_seconds(error) or (60.0 if error.code == 429 else 10.0)
            )
            logger.warning(
                "Gemini query embedding unavailable; using local text retrieval."
            )
            return self._lexical_search(query, rows, top_k)

        _validate_embeddings(query_embeddings, 1)
        query_embedding = tuple(query_embeddings[0])
        scored = []
        for source, page_number, text, embedding_json in rows:
            embedding = tuple(json.loads(embedding_json))
            score = _cosine_similarity(query_embedding, embedding)
            if score >= MIN_SIMILARITY_SCORE:
                scored.append(
                    RetrievedChunk(
                        source=source,
                        page_number=page_number,
                        text=text,
                        score=score,
                    )
                )
        return sorted(scored, key=lambda result: result.score, reverse=True)[:top_k]

    def search_local(self, query: str, top_k: int = 5) -> list[RetrievedChunk]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if not query.strip():
            return []

        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT source, page_number, text, embedding
                FROM knowledge_chunks
                """
            ).fetchall()
        return self._lexical_search(query, rows, top_k)

    @staticmethod
    def _lexical_search(
        query: str,
        rows: list[tuple[str, int, str, str]],
        top_k: int,
    ) -> list[RetrievedChunk]:
        stop_words = {
            "about", "after", "am", "and", "are", "can", "could",
            "does", "do", "eat", "feel", "for", "from", "have", "how",
            "i", "is", "it", "me", "my", "need", "of", "on", "or",
            "please", "should", "tell", "the", "to", "today", "was",
            "what", "when", "where", "which", "who", "why", "with",
            "would", "you", "your",
        }
        query_terms = {
            term.lower()
            for term in re.findall(r"\b[\w'-]{3,}\b", query)
            if term.lower() not in stop_words
        }
        if not query_terms:
            return []

        matches = []
        for source, page_number, text, _ in rows:
            document_terms = {
                term.lower() for term in re.findall(r"\b[\w'-]{3,}\b", text)
            }
            overlap = query_terms & document_terms
            if overlap:
                matches.append(
                    RetrievedChunk(
                        source=source,
                        page_number=page_number,
                        text=text,
                        score=len(overlap) / len(query_terms),
                    )
                )
        return sorted(matches, key=lambda result: result.score, reverse=True)[:top_k]


knowledge_base = KnowledgeBase()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build or refresh Gemini embeddings for the maternal knowledge base."
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Re-embed all documents instead of only changed files.",
    )
    args = parser.parse_args()
    count = knowledge_base.index_documents(rebuild=args.rebuild)
    print(f"Knowledge-base index updated; {count} chunks embedded.")


if __name__ == "__main__":
    main()
