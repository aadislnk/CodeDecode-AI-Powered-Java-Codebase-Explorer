package com.codedecode.dto.repository;

import java.time.Instant;
import java.util.UUID;
import com.codedecode.entity.CodeRepository;

public record RepositoryResponse(
		UUID id,
		String name,
		String fullName,
		String cloneUrl,
		String defaultBranch,
		String lastIndexedRevision,
		Instant createdAt,
		Instant updatedAt) {

	public static RepositoryResponse from(CodeRepository repository) {
		return new RepositoryResponse(
				repository.getId(),
				repository.getName(),
				repository.getFullName(),
				repository.getCloneUrl(),
				repository.getDefaultBranch(),
				repository.getLastIndexedRevision(),
				repository.getCreatedAt(),
				repository.getUpdatedAt());
	}
}
