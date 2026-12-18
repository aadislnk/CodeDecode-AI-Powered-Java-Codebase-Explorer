import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from typing import TYPE_CHECKING, Any

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer
else:
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:  # pragma: no cover - handled at initialization
        SentenceTransformer = Any
        _IMPORT_ERROR: ImportError | None = exc
    else:
        _IMPORT_ERROR = None

if TYPE_CHECKING:
    _IMPORT_ERROR: ImportError | None = None

MIN_EMBEDDING_DIMENSION = 1
MAX_EMBEDDING_DIMENSION = 16000


class EmbeddingError(RuntimeError):
    """Base error raised by the code-chunk embedding generator."""


class EmbeddingInitializationError(EmbeddingError):
    """Raised when the Sentence Transformers model cannot be loaded."""


class EmbeddingValidationError(EmbeddingError):
    """Raised when query text or generated vector output fails validation."""


@dataclass(frozen=True, slots=True)
class GeneratedQueryEmbedding:
    """Validated normalized query embedding matching stored code chunk embeddings."""

    query_text: str
    embedding_model: str
    embedding_dimension: int
    vector: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class EmbeddingInputChunk:
    """Persisted code chunk payload to encode into a vector embedding."""

    code_chunk_id: uuid.UUID
    repository_id: uuid.UUID
    content: str


@dataclass(frozen=True, slots=True)
class GeneratedEmbedding:
    """Validated vector embedding generated for a persisted code chunk."""

    code_chunk_id: uuid.UUID
    repository_id: uuid.UUID
    embedding_model: str
    embedding_dimension: int
    vector: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class EmbeddingFailure:
    """Represents a chunk whose embedding could not be generated."""

    code_chunk_id: uuid.UUID
    error: str


@dataclass(frozen=True, slots=True)
class EmbeddingBatchResult:
    """Structured outcome of batch-encoding code chunks."""

    processed_count: int
    succeeded_count: int
    failed_count: int
    embeddings: tuple[GeneratedEmbedding, ...]
    failures: tuple[EmbeddingFailure, ...]


@lru_cache(maxsize=2)
def load_sentence_transformer(
    model_name: str = settings.EMBEDDING_MODEL_NAME,
) -> "SentenceTransformer":
    """Load and cache the SentenceTransformer model once for reuse across jobs."""
    if _IMPORT_ERROR is not None:
        raise EmbeddingInitializationError(
            "The 'sentence-transformers' dependency is not installed."
        ) from _IMPORT_ERROR

    normalized_name = model_name.strip()
    if not normalized_name:
        raise ValueError("model_name must not be blank.")

    try:
        return SentenceTransformer(normalized_name)
    except Exception as exc:
        raise EmbeddingInitializationError(
            f"Failed to load SentenceTransformer model '{normalized_name}': {exc}"
        ) from exc


class CodeChunkEmbeddingGenerator:
    """Batch-encodes persisted code chunk text into validated vector embeddings."""

    def __init__(
        self,
        *,
        model_name: str = settings.EMBEDDING_MODEL_NAME,
        expected_dimension: int = settings.EMBEDDING_DIMENSION,
        batch_size: int = settings.EMBEDDING_BATCH_SIZE,
        model: "SentenceTransformer | None" = None,
    ) -> None:
        normalized_name = model_name.strip()
        if not normalized_name:
            raise ValueError("model_name must not be blank.")
        if not (MIN_EMBEDDING_DIMENSION <= expected_dimension <= MAX_EMBEDDING_DIMENSION):
            raise ValueError(
                f"expected_dimension must be between {MIN_EMBEDDING_DIMENSION} "
                f"and {MAX_EMBEDDING_DIMENSION}."
            )
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero.")

        self._model_name = normalized_name
        self._expected_dimension = expected_dimension
        self._batch_size = batch_size
        self._model = model if model is not None else load_sentence_transformer(normalized_name)
        self._encode_lock = Lock()

    @property
    def model_name(self) -> str:
        """Return the embedding model identifier."""
        return self._model_name

    @property
    def expected_dimension(self) -> int:
        """Return the expected vector dimension matching code_embeddings.embedding_dimension."""
        return self._expected_dimension

    def generate_query_embedding(self, query: str) -> GeneratedQueryEmbedding:
        """Encode a natural-language query into a normalized, validated embedding."""
        if not isinstance(query, str) or not query.strip():
            raise EmbeddingValidationError("Query must be a non-empty string.")

        normalized_query = query.strip()
        try:
            with self._encode_lock:
                raw_vectors = self._model.encode(
                    [normalized_query],
                    batch_size=1,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
        except Exception as exc:
            raise EmbeddingError(f"Failed to encode query embedding: {exc}") from exc

        if len(raw_vectors) != 1:
            raise EmbeddingValidationError(
                f"Expected 1 query embedding vector, got {len(raw_vectors)}."
            )

        try:
            vector = _validate_vector(raw_vectors[0], self._expected_dimension)
        except (TypeError, ValueError) as exc:
            raise EmbeddingValidationError(str(exc)) from exc

        return GeneratedQueryEmbedding(
            query_text=normalized_query,
            embedding_model=self._model_name,
            embedding_dimension=self._expected_dimension,
            vector=vector,
        )

    def encode_query(self, query: str) -> tuple[float, ...]:
        """Return the normalized vector tuple for a natural-language query."""
        return self.generate_query_embedding(query).vector

    def generate_batch(self, chunks: Iterable[EmbeddingInputChunk]) -> EmbeddingBatchResult:
        """Generate validated embeddings for chunks in batches."""
        chunk_list = list(chunks)
        embeddings: list[GeneratedEmbedding] = []
        failures: list[EmbeddingFailure] = []
        valid_chunks: list[EmbeddingInputChunk] = []

        for chunk in chunk_list:
            if not isinstance(chunk.content, str) or not chunk.content.strip():
                failures.append(
                    EmbeddingFailure(
                        code_chunk_id=chunk.code_chunk_id,
                        error="Chunk content is empty.",
                    )
                )
                continue
            valid_chunks.append(chunk)

        for start in range(0, len(valid_chunks), self._batch_size):
            batch = valid_chunks[start : start + self._batch_size]
            self._encode_slice(batch, embeddings=embeddings, failures=failures)

        return EmbeddingBatchResult(
            processed_count=len(chunk_list),
            succeeded_count=len(embeddings),
            failed_count=len(failures),
            embeddings=tuple(embeddings),
            failures=tuple(failures),
        )

    def _encode_slice(
        self,
        batch: Sequence[EmbeddingInputChunk],
        *,
        embeddings: list[GeneratedEmbedding],
        failures: list[EmbeddingFailure],
    ) -> None:
        texts = [chunk.content for chunk in batch]
        try:
            with self._encode_lock:
                raw_vectors = self._model.encode(
                    texts,
                    batch_size=len(batch),
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
        except Exception as exc:
            for chunk in batch:
                failures.append(
                    EmbeddingFailure(
                        code_chunk_id=chunk.code_chunk_id,
                        error=f"Embedding model encoding failed: {exc}",
                    )
                )
            return

        if len(raw_vectors) != len(batch):
            for chunk in batch:
                failures.append(
                    EmbeddingFailure(
                        code_chunk_id=chunk.code_chunk_id,
                        error=(
                            f"Model returned {len(raw_vectors)} vectors for a batch of "
                            f"{len(batch)} chunks."
                        ),
                    )
                )
            return

        for chunk, raw_vec in zip(batch, raw_vectors, strict=True):
            try:
                vector = _validate_vector(raw_vec, self._expected_dimension)
            except (TypeError, ValueError) as exc:
                failures.append(
                    EmbeddingFailure(code_chunk_id=chunk.code_chunk_id, error=str(exc))
                )
                continue

            embeddings.append(
                GeneratedEmbedding(
                    code_chunk_id=chunk.code_chunk_id,
                    repository_id=chunk.repository_id,
                    embedding_model=self._model_name,
                    embedding_dimension=self._expected_dimension,
                    vector=vector,
                )
            )


def _validate_vector(raw_vec: Any, expected_dimension: int) -> tuple[float, ...]:
    vector = tuple(float(value) for value in raw_vec)
    if len(vector) != expected_dimension:
        raise ValueError(
            f"Expected embedding dimension {expected_dimension}, got {len(vector)}."
        )
    if not all(math.isfinite(value) for value in vector):
        raise ValueError("Embedding vector contains non-finite values.")
    return vector


@lru_cache(maxsize=1)
def get_embedding_generator() -> CodeChunkEmbeddingGenerator:
    """Return a shared, reusable CodeChunkEmbeddingGenerator instance."""
    return CodeChunkEmbeddingGenerator()


def generate_query_embedding(query: str) -> GeneratedQueryEmbedding:
    """Encode a natural-language query using the shared embedding generator."""
    return get_embedding_generator().generate_query_embedding(query)
