package com.codedecode.service;

import java.time.Instant;
import java.util.List;
import java.util.UUID;
import com.codedecode.dto.indexing.IndexingJobResponse;
import com.codedecode.entity.CodeRepository;
import com.codedecode.entity.IndexingJob;
import com.codedecode.entity.IndexingJobStatus;
import com.codedecode.entity.IndexingJobType;
import com.codedecode.exception.DuplicateActiveIndexingJobException;
import com.codedecode.exception.InvalidIndexingJobStateException;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.integration.postgres.IndexingJobNotificationPublisher;
import com.codedecode.repository.CodeRepositoryRepository;
import com.codedecode.repository.IndexingJobRepository;
import com.codedecode.security.CurrentUserService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class IndexingJobService {

	private static final List<IndexingJobStatus> ACTIVE_INDEXING_STATUSES = List.of(
			IndexingJobStatus.QUEUED,
			IndexingJobStatus.PROCESSING,
			IndexingJobStatus.RETRY_WAIT);

	private final IndexingJobRepository indexingJobRepository;
	private final CodeRepositoryRepository codeRepositoryRepository;
	private final CurrentUserService currentUserService;
	private final ResourceOwnershipService resourceOwnershipService;
	private final IndexingJobNotificationPublisher indexingJobNotificationPublisher;

	public IndexingJobService(
			IndexingJobRepository indexingJobRepository,
			CodeRepositoryRepository codeRepositoryRepository,
			CurrentUserService currentUserService,
			ResourceOwnershipService resourceOwnershipService,
			IndexingJobNotificationPublisher indexingJobNotificationPublisher) {
		this.indexingJobRepository = indexingJobRepository;
		this.codeRepositoryRepository = codeRepositoryRepository;
		this.currentUserService = currentUserService;
		this.resourceOwnershipService = resourceOwnershipService;
		this.indexingJobNotificationPublisher = indexingJobNotificationPublisher;
	}

	@Transactional
	public IndexingJobResponse createIndexingJob(UUID repositoryId) {
		CodeRepository repository = codeRepositoryRepository
				.findByIdAndOwnerIdForUpdate(repositoryId, currentUserService.getCurrentUserId())
				.orElseThrow(() -> new ResourceNotFoundException("Repository not found."));
		if (indexingJobRepository.existsByRepository_IdAndJobTypeAndStatusIn(
				repository.getId(),
				IndexingJobType.REPOSITORY_INDEX,
				ACTIVE_INDEXING_STATUSES)) {
			throw new DuplicateActiveIndexingJobException();
		}

		IndexingJob job = new IndexingJob(repository, IndexingJobType.REPOSITORY_INDEX);
		job.setStatus(IndexingJobStatus.QUEUED);
		IndexingJob savedJob = indexingJobRepository.saveAndFlush(job);
		indexingJobNotificationPublisher.notifyJobAvailable();
		return IndexingJobResponse.from(savedJob);
	}

	@Transactional(readOnly = true)
	public List<IndexingJobResponse> listIndexingJobs(UUID repositoryId) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);
		return indexingJobRepository.findByRepository_IdOrderByCreatedAtDesc(repositoryId).stream()
				.map(IndexingJobResponse::from)
				.toList();
	}

	@Transactional(readOnly = true)
	public IndexingJobResponse getIndexingJob(UUID jobId) {
		return IndexingJobResponse.from(resourceOwnershipService.requireOwnedIndexingJob(jobId));
	}

	@Transactional
	public IndexingJobResponse cancelIndexingJob(UUID jobId) {
		IndexingJob job = resourceOwnershipService.requireOwnedIndexingJob(jobId);
		if (job.getStatus() == IndexingJobStatus.CANCELLED) {
			return IndexingJobResponse.from(job);
		}
		if (job.getStatus() != IndexingJobStatus.QUEUED
				&& job.getStatus() != IndexingJobStatus.RETRY_WAIT) {
			throw new InvalidIndexingJobStateException(
					"Only queued or waiting indexing jobs can be cancelled.");
		}
		job.setStatus(IndexingJobStatus.CANCELLED);
		job.setCompletedAt(Instant.now());
		return IndexingJobResponse.from(indexingJobRepository.saveAndFlush(job));
	}

	@Transactional
	public IndexingJobResponse retryIndexingJob(UUID jobId) {
		IndexingJob job = resourceOwnershipService.requireOwnedIndexingJob(jobId);
		if (job.getStatus() != IndexingJobStatus.FAILED) {
			throw new InvalidIndexingJobStateException("Only failed indexing jobs can be retried.");
		}
		job.setStatus(IndexingJobStatus.QUEUED);
		job.setAttemptCount(0);
		job.setAvailableAt(Instant.now());
		job.setClaimedBy(null);
		job.setClaimToken(null);
		job.setLeaseExpiresAt(null);
		job.setLastError(null);
		job.setStartedAt(null);
		job.setCompletedAt(null);
		IndexingJob savedJob = indexingJobRepository.saveAndFlush(job);
		indexingJobNotificationPublisher.notifyJobAvailable();
		return IndexingJobResponse.from(savedJob);
	}
}
