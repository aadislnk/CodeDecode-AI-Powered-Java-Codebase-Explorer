package com.codedecode.dto.indexing;

import java.time.Instant;
import java.util.Locale;
import java.util.UUID;
import com.codedecode.entity.IndexingJob;

public record IndexingJobResponse(
		UUID id,
		UUID repositoryId,
		String jobType,
		String status,
		int attemptCount,
		int maxAttempts,
		String lastError,
		Instant createdAt,
		Instant updatedAt,
		Instant startedAt,
		Instant completedAt) {

	public static IndexingJobResponse from(IndexingJob job) {
		return new IndexingJobResponse(
				job.getId(),
				job.getRepository().getId(),
				job.getJobType().name().toLowerCase(Locale.ROOT),
				job.getStatus().name().toLowerCase(Locale.ROOT),
				job.getAttemptCount(),
				job.getMaxAttempts(),
				job.getLastError(),
				job.getCreatedAt(),
				job.getUpdatedAt(),
				job.getStartedAt(),
				job.getCompletedAt());
	}
}
