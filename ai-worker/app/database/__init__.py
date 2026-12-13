from app.database.code_chunks import (
    CodeChunkPersistenceError,
    CodeChunkStore,
    PersistedCodeChunk,
    persist_code_chunks_for_file,
)
from app.database.code_embeddings import (
    CodeEmbeddingPersistenceError,
    CodeEmbeddingStore,
    CodeEmbeddingValidationError,
    format_pgvector_literal,
    persist_code_embeddings,
)
from app.database.connection import Database
from app.database.conversations import (
    ConversationNotFoundError,
    ConversationRecord,
    ConversationStore,
    ConversationStoreError,
    ConversationValidationError,
    MessageRecord,
    get_conversation_by_id,
    list_recent_conversation_messages,
    save_assistant_message,
)
from app.database.dependency_resolution import (
    DependencyResolutionError,
    DependencyResolutionStore,
    resolve_repository_dependencies,
)
from app.database.java_index import (
    ExtractedJavaFile,
    JavaIndexPersistenceError,
    JavaIndexPersistenceResult,
    JavaIndexStore,
    PersistedJavaFileIds,
    persist_extracted_java_index,
)
from app.database.jobs import ClaimedIndexingJob, JobClaimer, claim_next_indexing_job
from app.database.leases import (
    ExpiredLeaseRecoveryResult,
    JobLeaseManager,
    LeaseHeartbeat,
    recover_expired_indexing_leases,
    renew_indexing_job_lease,
)
from app.database.lifecycle import (
    JobFailureResult,
    JobLifecycleUpdater,
    mark_indexing_job_failed,
    mark_indexing_job_succeeded,
    record_indexing_job_failure,
)
from app.database.listener import JobNotificationListener
from app.database.repositories import RepositoryRecord, RepositoryStore, get_repository_by_id
from app.database.source_contents import (
    SourceContentError,
    SourceFileContentRecord,
    SourceFileContentStore,
    compute_content_hash,
    get_source_file_content,
)

__all__ = [
    "ClaimedIndexingJob",
    "CodeChunkPersistenceError",
    "CodeChunkStore",
    "CodeEmbeddingPersistenceError",
    "CodeEmbeddingStore",
    "CodeEmbeddingValidationError",
    "ConversationNotFoundError",
    "ConversationRecord",
    "ConversationStore",
    "ConversationStoreError",
    "ConversationValidationError",
    "Database",
    "DependencyResolutionError",
    "DependencyResolutionStore",
    "ExpiredLeaseRecoveryResult",
    "ExtractedJavaFile",
    "JavaIndexPersistenceError",
    "JavaIndexPersistenceResult",
    "JavaIndexStore",
    "JobClaimer",
    "JobFailureResult",
    "JobLeaseManager",
    "JobLifecycleUpdater",
    "JobNotificationListener",
    "LeaseHeartbeat",
    "MessageRecord",
    "PersistedCodeChunk",
    "PersistedJavaFileIds",
    "RepositoryRecord",
    "RepositoryStore",
    "SourceContentError",
    "SourceFileContentRecord",
    "SourceFileContentStore",
    "claim_next_indexing_job",
    "compute_content_hash",
    "format_pgvector_literal",
    "get_conversation_by_id",
    "get_repository_by_id",
    "get_source_file_content",
    "list_recent_conversation_messages",
    "mark_indexing_job_failed",
    "mark_indexing_job_succeeded",
    "persist_code_chunks_for_file",
    "persist_code_embeddings",
    "persist_extracted_java_index",
    "record_indexing_job_failure",
    "recover_expired_indexing_leases",
    "renew_indexing_job_lease",
    "resolve_repository_dependencies",
    "save_assistant_message",
]