import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from app.chunking.java_chunker import ChunkType
from app.config import settings
from app.database.connection import Database
from app.embeddings import (
    CodeChunkEmbeddingGenerator,
    EmbeddingError,
    EmbeddingValidationError,
    get_embedding_generator,
)
from app.retrieval.vector_search import (
    DEFAULT_TOP_K,
    SimilarCodeChunk,
    VectorSearchError,
    VectorSearchValidationError,
    VectorSimilaritySearcher,
)


class SemanticSearchError(RuntimeError):
    """Base error raised when coordinating semantic code search."""


class SemanticSearchValidationError(SemanticSearchError):
    """Raised when semantic search inputs or filters are invalid."""


@dataclass(frozen=True, slots=True)
class SemanticSearchResult:
    """Structured semantic search output for a natural-language query."""

    repository_id: uuid.UUID
    query: str
    embedding_model: str
    embedding_dimension: int
    total_results: int
    results: tuple[SimilarCodeChunk, ...]


def _parse_uuid(value: uuid.UUID | str, *, field_name: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise SemanticSearchValidationError(f"{field_name} must be a valid UUID.") from exc


class SemanticCodeSearcher:
    """Coordinates query embedding generation and pgvector similarity retrieval."""

    def __init__(
        self,
        searcher: VectorSimilaritySearcher,
        *,
        embedding_generator: CodeChunkEmbeddingGenerator | None = None,
    ) -> None:
        self._searcher = searcher
        self._embedding_generator = embedding_generator

    def search(
        self,
        *,
        repository_id: uuid.UUID | str,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float | None = None,
        chunk_types: Iterable[ChunkType | str] | None = None,
        source_file_id: uuid.UUID | str | None = None,
        file_path: str | None = None,
    ) -> SemanticSearchResult:
        """Encode query and retrieve the top-K matching code chunks for repository_id."""
        resolved_repo_id = _parse_uuid(repository_id, field_name="repository_id")
        resolved_file_id = (
            _parse_uuid(source_file_id, field_name="source_file_id")
            if source_file_id is not None
            else None
        )

        if not isinstance(query, str) or not query.strip():
            raise SemanticSearchValidationError("query must be a non-empty string.")

        generator = (
            self._embedding_generator
            if self._embedding_generator is not None
            else get_embedding_generator()
        )

        if generator.model_name != self._searcher.embedding_model:
            raise SemanticSearchValidationError(
                f"Embedding model mismatch: generator uses '{generator.model_name}' "
                f"but searcher expects '{self._searcher.embedding_model}'."
            )
        if generator.expected_dimension != self._searcher.expected_dimension:
            raise SemanticSearchValidationError(
                f"Embedding dimension mismatch: generator uses {generator.expected_dimension} "
                f"but searcher expects {self._searcher.expected_dimension}."
            )

        try:
            query_embedding = generator.generate_query_embedding(query)
        except EmbeddingValidationError as exc:
            raise SemanticSearchValidationError(str(exc)) from exc
        except EmbeddingError as exc:
            raise SemanticSearchError(f"Query embedding failed: {exc}") from exc

        try:
            matches = self._searcher.search(
                repository_id=resolved_repo_id,
                query_vector=query_embedding.vector,
                top_k=top_k,
                min_similarity=min_similarity,
                chunk_types=chunk_types,
                source_file_id=resolved_file_id,
                file_path=file_path,
            )
        except VectorSearchValidationError as exc:
            raise SemanticSearchValidationError(str(exc)) from exc
        except VectorSearchError as exc:
            raise SemanticSearchError(f"Vector similarity search failed: {exc}") from exc

        results = tuple(matches)
        return SemanticSearchResult(
            repository_id=resolved_repo_id,
            query=query_embedding.query_text,
            embedding_model=query_embedding.embedding_model,
            embedding_dimension=query_embedding.embedding_dimension,
            total_results=len(results),
            results=results,
        )


def build_semantic_searcher(
    database: Database,
    *,
    embedding_model: str = settings.EMBEDDING_MODEL_NAME,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
    embedding_generator: CodeChunkEmbeddingGenerator | None = None,
) -> SemanticCodeSearcher:
    """Construct a SemanticCodeSearcher backed by PostgreSQL pgvector."""
    searcher = VectorSimilaritySearcher(
        database,
        embedding_model=embedding_model,
        expected_dimension=expected_dimension,
    )
    return SemanticCodeSearcher(
        searcher,
        embedding_generator=embedding_generator,
    )
