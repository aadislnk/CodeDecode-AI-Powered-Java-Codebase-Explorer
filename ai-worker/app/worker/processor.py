import logging
import uuid
from collections.abc import Callable

import psycopg
from psycopg_pool import PoolTimeout

from app.analysis import JavaAnalysisPipeline
from app.chunking import JavaCodeChunker
from app.config import settings
from app.database import (
    ClaimedIndexingJob,
    CodeChunkStore,
    CodeEmbeddingStore,
    ConversationStore,
    Database,
    DependencyResolutionStore,
    JavaIndexStore,
    JobClaimer,
    JobLeaseManager,
    JobLifecycleUpdater,
    JobNotificationListener,
    RepositoryStore,
)
from app.rag import ContextBuilder, LlmClient, RagPromptBuilder
from app.repository import JavaFileDiscoverer, RepositoryNotFoundError, WorkspaceManager
from app.retrieval import DEFAULT_TOP_K, build_semantic_searcher
from app.worker.dispatcher import JobDispatcher
from app.worker.indexing_pipeline import (
    RepositoryIndexingPipeline,
    RepositoryIndexingResult,
)
from app.worker.poller import JobPoller
from app.worker.qa_processor import (
    DEFAULT_HISTORY_LIMIT,
    QUESTION_ANSWER_JOB_TYPE,
    QuestionAnswerProcessor,
)
from app.worker.search_processor import (
    SEMANTIC_SEARCH_JOB_TYPE,
    SemanticSearchProcessor,
)

LOGGER = logging.getLogger(__name__)

SUPPORTED_JOB_TYPE = "repository_index"

IndexedResultHandler = Callable[[RepositoryIndexingResult], None]


class RepositoryJobProcessor:
    """Coordinates job lifecycle, workspace cleanup, and repository indexing execution."""

    def __init__(
        self,
        indexing_pipeline: RepositoryIndexingPipeline,
        lifecycle_updater: JobLifecycleUpdater,
        workspace_manager: WorkspaceManager,
        *,
        on_indexed: IndexedResultHandler | None = None,
    ) -> None:
        self._indexing_pipeline = indexing_pipeline
        self._lifecycle = lifecycle_updater
        self._workspace_manager = workspace_manager
        self._on_indexed = on_indexed

    def __call__(self, job: ClaimedIndexingJob) -> None:
        """Allow the processor instance to be passed directly as JobPoller's handler."""
        self.handle_job(job)

    def handle_job(self, job: ClaimedIndexingJob) -> RepositoryIndexingResult | None:
        """Execute a claimed indexing job, record its outcome, and clean up its workspace."""
        if job.job_type != SUPPORTED_JOB_TYPE:
            message = f"Unsupported indexing job type: {job.job_type}."
            LOGGER.warning("Rejecting job %s: %s", job.id, message)
            self._record_failure(job, message, retryable=False)
            return None

        try:
            result = self._indexing_pipeline.run(job, self._workspace_manager)
            if self._on_indexed is not None:
                self._on_indexed(result)
            self._record_success(job)
            return result
        except RepositoryNotFoundError as exc:
            LOGGER.warning("Repository lookup failed for job %s: %s", job.id, exc)
            self._record_failure(job, str(exc), retryable=False)
            return None
        except Exception as exc:
            LOGGER.exception("Processing failed for indexing job %s.", job.id)
            self._record_failure(job, str(exc) or type(exc).__name__, retryable=True)
            return None
        finally:
            self._cleanup_workspace(job.id)

    def _record_success(self, job: ClaimedIndexingJob) -> None:
        try:
            updated = self._lifecycle.mark_succeeded(job.id, job.claim_token)
            if not updated:
                LOGGER.warning(
                    "Skipped marking job %s succeeded because claim token %s is no longer valid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record success for indexing job %s.", job.id)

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
                    "Skipped recording failure for job %s because claim token %s is no longer valid.",
                    job.id,
                    job.claim_token,
                )
            else:
                LOGGER.info(
                    "Recorded failure for job %s (status=%s, attempt=%d/%d).",
                    job.id,
                    outcome.status,
                    outcome.attempt_count,
                    outcome.max_attempts,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record failure for indexing job %s.", job.id)

    def _cleanup_workspace(self, job_id: uuid.UUID) -> None:
        self._workspace_manager.cleanup_workspace(job_id, ignore_errors=True)


def build_repository_poller(
    database: Database,
    *,
    listener: JobNotificationListener | None = None,
    on_indexed: IndexedResultHandler | None = None,
    llm_client: LlmClient | None = None,
    qa_top_k: int = DEFAULT_TOP_K,
    qa_min_similarity: float | None = None,
    qa_history_limit: int = DEFAULT_HISTORY_LIMIT,
    clone_timeout_seconds: float = settings.GITHUB_CLONE_TIMEOUT_SECONDS,
    git_executable: str = "git",
) -> JobPoller:
    """Assemble a JobPoller routing repository_index and question_answer jobs."""
    claimer = JobClaimer(database)
    repository_store = RepositoryStore(database)
    lifecycle_updater = JobLifecycleUpdater(database)
    lease_manager = JobLeaseManager(database)

    indexing_pipeline = RepositoryIndexingPipeline(
        repository_store=repository_store,
        discoverer=JavaFileDiscoverer(),
        analysis_pipeline=JavaAnalysisPipeline(),
        index_store=JavaIndexStore(database),
        dependency_resolution_store=DependencyResolutionStore(database),
        chunker=JavaCodeChunker(),
        chunk_store=CodeChunkStore(database),
        embedding_store=CodeEmbeddingStore(database),
        clone_timeout_seconds=clone_timeout_seconds,
        git_executable=git_executable,
    )
    repository_processor = RepositoryJobProcessor(
        indexing_pipeline=indexing_pipeline,
        lifecycle_updater=lifecycle_updater,
        workspace_manager=WorkspaceManager(),
        on_indexed=on_indexed,
    )
    semantic_searcher = build_semantic_searcher(database)
    qa_processor = QuestionAnswerProcessor(
        conversation_store=ConversationStore(database),
        semantic_searcher=semantic_searcher,
        lifecycle_updater=lifecycle_updater,
        repository_store=repository_store,
        context_builder=ContextBuilder(),
        prompt_builder=RagPromptBuilder(),
        llm_client=llm_client,
        top_k=qa_top_k,
        min_similarity=qa_min_similarity,
        history_limit=qa_history_limit,
    )
    search_processor = SemanticSearchProcessor(
        semantic_searcher=semantic_searcher,
        lifecycle_updater=lifecycle_updater,
    )
    dispatcher = JobDispatcher(
        {
            SUPPORTED_JOB_TYPE: repository_processor,
            QUESTION_ANSWER_JOB_TYPE: qa_processor,
            SEMANTIC_SEARCH_JOB_TYPE: search_processor,
        },
        lifecycle_updater=lifecycle_updater,
        lease_manager=lease_manager,
    )
    return JobPoller(
        claimer,
        listener=listener,
        lease_manager=lease_manager,
        on_job_claimed=dispatcher,
    )


build_worker_poller = build_repository_poller
