import logging
import uuid
from dataclasses import dataclass

import psycopg
from psycopg_pool import PoolTimeout

from app.database import (
    ClaimedIndexingJob,
    ConversationNotFoundError,
    ConversationStore,
    ConversationValidationError,
    JobLifecycleUpdater,
    MessageRecord,
    RepositoryStore,
)
from app.rag import (
    BuiltRagContext,
    ContextBuilder,
    ContextValidationError,
    LlmClient,
    LlmClientError,
    PromptValidationError,
    RagCitation,
    RagPromptBuilder,
    TokenUsage,
    create_llm_client,
)
from app.retrieval import (
    DEFAULT_TOP_K,
    SemanticCodeSearcher,
    SemanticSearchResult,
    SemanticSearchValidationError,
)

LOGGER = logging.getLogger(__name__)

QUESTION_ANSWER_JOB_TYPE = "question_answer"
DEFAULT_HISTORY_LIMIT = 10
_INSUFFICIENT_CONTEXT_ANSWER = (
    "I could not find relevant indexed code in this repository to answer your question. "
    "Ensure the repository has been indexed and try rephrasing with specific class, "
    "method, or file names."
)


class QuestionAnswerPayloadError(ValueError):
    """Raised when a question_answer job payload is missing required fields."""


@dataclass(frozen=True, slots=True)
class QuestionAnswerPayload:
    """Validated payload extracted from a question_answer indexing job."""

    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    question: str
    repository_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class QuestionAnswerResult:
    """Structured outcome of processing a question_answer job."""

    job_id: uuid.UUID
    conversation_id: uuid.UUID
    assistant_message_id: uuid.UUID
    answer: str
    citations: tuple[RagCitation, ...]
    retrieved_chunk_count: int
    included_chunk_count: int
    dropped_chunk_count: int
    llm_called: bool
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage | None = None


def _parse_uuid(value: object, *, field_name: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if value is None:
        raise QuestionAnswerPayloadError(f"Missing required payload field '{field_name}'.")
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise QuestionAnswerPayloadError(
            f"Payload field '{field_name}' must be a valid UUID."
        ) from exc


def parse_qa_payload(job: ClaimedIndexingJob) -> QuestionAnswerPayload:
    """Validate and extract QuestionAnswerPayload from a claimed indexing job."""
    if job.job_type != QUESTION_ANSWER_JOB_TYPE:
        raise QuestionAnswerPayloadError(
            f"Expected job_type '{QUESTION_ANSWER_JOB_TYPE}', got '{job.job_type}'."
        )

    payload = job.payload or {}
    conversation_id = _parse_uuid(payload.get("conversation_id"), field_name="conversation_id")
    user_message_id = _parse_uuid(payload.get("user_message_id"), field_name="user_message_id")
    repository_id = _parse_uuid(job.repository_id, field_name="repository_id")

    raw_question = payload.get("question")
    if not isinstance(raw_question, str) or not raw_question.strip():
        raise QuestionAnswerPayloadError("Payload field 'question' must be a non-empty string.")

    return QuestionAnswerPayload(
        conversation_id=conversation_id,
        user_message_id=user_message_id,
        question=raw_question.strip(),
        repository_id=repository_id,
    )


class QuestionAnswerProcessor:
    """Processes claimed question_answer jobs through retrieval, prompt, LLM, and storage."""

    def __init__(
        self,
        conversation_store: ConversationStore,
        semantic_searcher: SemanticCodeSearcher,
        lifecycle_updater: JobLifecycleUpdater,
        *,
        repository_store: RepositoryStore | None = None,
        context_builder: ContextBuilder | None = None,
        prompt_builder: RagPromptBuilder | None = None,
        llm_client: LlmClient | None = None,
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float | None = None,
        history_limit: int = DEFAULT_HISTORY_LIMIT,
    ) -> None:
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero.")
        if history_limit <= 0:
            raise ValueError("history_limit must be greater than zero.")

        self._conversation_store = conversation_store
        self._semantic_searcher = semantic_searcher
        self._lifecycle = lifecycle_updater
        self._repository_store = repository_store
        self._context_builder = context_builder if context_builder is not None else ContextBuilder()
        self._prompt_builder = prompt_builder if prompt_builder is not None else RagPromptBuilder()
        self._llm_client = llm_client
        self._top_k = top_k
        self._min_similarity = min_similarity
        self._history_limit = history_limit

    def __call__(self, job: ClaimedIndexingJob) -> None:
        """Allow the processor instance to be invoked directly as a JobPoller handler."""
        self.handle_job(job)

    def handle_job(self, job: ClaimedIndexingJob) -> QuestionAnswerResult | None:
        """Execute a question_answer job and update job lifecycle state safely."""
        try:
            result = self._process(job)
            self._record_success(job)
            return result
        except (
            QuestionAnswerPayloadError,
            ConversationNotFoundError,
            ConversationValidationError,
            SemanticSearchValidationError,
            ContextValidationError,
            PromptValidationError,
        ) as exc:
            LOGGER.warning("Non-retryable failure for Q&A job %s: %s", job.id, exc)
            self._record_failure(job, str(exc), retryable=False)
            return None
        except LlmClientError as exc:
            LOGGER.warning(
                "LLM error for Q&A job %s (retryable=%s): %s",
                job.id,
                exc.retryable,
                exc,
            )
            self._record_failure(job, str(exc), retryable=exc.retryable)
            return None
        except Exception as exc:
            LOGGER.exception("Unexpected error processing Q&A job %s.", job.id)
            self._record_failure(
                job,
                f"Question answering failed: {type(exc).__name__}",
                retryable=True,
            )
            return None

    def _process(self, job: ClaimedIndexingJob) -> QuestionAnswerResult:
        qa_payload = parse_qa_payload(job)
        history = self._load_conversation_history(qa_payload)
        search_result = self._retrieve_code(qa_payload)
        built_context = self._context_builder.build(search_result)

        if not built_context.included_chunks:
            return self._save_insufficient_context_reply(
                job=job,
                qa_payload=qa_payload,
                search_result=search_result,
                built_context=built_context,
            )

        repository_name = self._resolve_repository_name(qa_payload.repository_id)
        built_prompt = self._prompt_builder.build(
            question=qa_payload.question,
            context=built_context,
            history=history,
            repository_name=repository_name,
        )

        llm_client = self._llm_client if self._llm_client is not None else create_llm_client()
        llm_response = llm_client.generate(built_prompt)

        saved_message = self._conversation_store.save_assistant_message(
            conversation_id=qa_payload.conversation_id,
            repository_id=qa_payload.repository_id,
            job_id=job.id,
            content=llm_response.answer,
            citations=[citation.to_dict() for citation in built_context.citations],
        )

        return QuestionAnswerResult(
            job_id=job.id,
            conversation_id=qa_payload.conversation_id,
            assistant_message_id=saved_message.id,
            answer=saved_message.content,
            citations=built_context.citations,
            retrieved_chunk_count=search_result.total_results,
            included_chunk_count=len(built_context.included_chunks),
            dropped_chunk_count=built_context.dropped_count,
            llm_called=True,
            provider=llm_response.provider,
            model=llm_response.model,
            usage=llm_response.usage,
        )

    def _load_conversation_history(
        self,
        qa_payload: QuestionAnswerPayload,
    ) -> list[MessageRecord]:
        conversation = self._conversation_store.get_conversation(
            qa_payload.conversation_id,
            repository_id=qa_payload.repository_id,
        )
        if conversation is None:
            raise ConversationNotFoundError(
                f"Conversation {qa_payload.conversation_id} was not found for repository "
                f"{qa_payload.repository_id}."
            )

        recent = self._conversation_store.list_recent_messages(
            qa_payload.conversation_id,
            limit=self._history_limit,
            repository_id=qa_payload.repository_id,
        )
        return [msg for msg in recent if msg.id != qa_payload.user_message_id]

    def _retrieve_code(self, qa_payload: QuestionAnswerPayload) -> SemanticSearchResult:
        return self._semantic_searcher.search(
            repository_id=qa_payload.repository_id,
            query=qa_payload.question,
            top_k=self._top_k,
            min_similarity=self._min_similarity,
        )

    def _resolve_repository_name(self, repository_id: uuid.UUID) -> str | None:
        if self._repository_store is None:
            return None
        record = self._repository_store.get_by_id(repository_id)
        return record.full_name if record is not None else None

    def _save_insufficient_context_reply(
        self,
        *,
        job: ClaimedIndexingJob,
        qa_payload: QuestionAnswerPayload,
        search_result: SemanticSearchResult,
        built_context: BuiltRagContext,
    ) -> QuestionAnswerResult:
        saved_message = self._conversation_store.save_assistant_message(
            conversation_id=qa_payload.conversation_id,
            repository_id=qa_payload.repository_id,
            job_id=job.id,
            content=_INSUFFICIENT_CONTEXT_ANSWER,
            citations=(),
        )
        return QuestionAnswerResult(
            job_id=job.id,
            conversation_id=qa_payload.conversation_id,
            assistant_message_id=saved_message.id,
            answer=saved_message.content,
            citations=(),
            retrieved_chunk_count=search_result.total_results,
            included_chunk_count=0,
            dropped_chunk_count=built_context.dropped_count,
            llm_called=False,
        )

    def _record_success(self, job: ClaimedIndexingJob) -> None:
        try:
            updated = self._lifecycle.mark_succeeded(job.id, job.claim_token)
            if not updated:
                LOGGER.warning(
                    "Skipped marking Q&A job %s succeeded because claim token %s is invalid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record success for Q&A job %s.", job.id)

    def _record_failure(
        self,
        job: ClaimedIndexingJob,
        error_message: str,
        *,
        retryable: bool,
    ) -> None:
        try:
            outcome = self._lifecycle.record_failure(
                job.id,
                job.claim_token,
                error_message,
                retryable=retryable,
            )
            if outcome is None:
                LOGGER.warning(
                    "Skipped recording failure for Q&A job %s because claim token %s is invalid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record failure for Q&A job %s.", job.id)
