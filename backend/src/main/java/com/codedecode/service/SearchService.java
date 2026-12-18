package com.codedecode.service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import com.codedecode.dto.search.SemanticSearchJobResponse;
import com.codedecode.dto.search.SemanticSearchRequest;
import com.codedecode.entity.CodeRepository;
import com.codedecode.entity.IndexingJob;
import com.codedecode.entity.IndexingJobStatus;
import com.codedecode.entity.IndexingJobType;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.integration.postgres.IndexingJobNotificationPublisher;
import com.codedecode.repository.IndexingJobRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class SearchService {

	private static final int DEFAULT_TOP_K = 10;
	private static final int SEARCH_MAX_ATTEMPTS = 2;

	private final IndexingJobRepository indexingJobRepository;
	private final ResourceOwnershipService resourceOwnershipService;
	private final IndexingJobNotificationPublisher indexingJobNotificationPublisher;

	public SearchService(
			IndexingJobRepository indexingJobRepository,
			ResourceOwnershipService resourceOwnershipService,
			IndexingJobNotificationPublisher indexingJobNotificationPublisher) {
		this.indexingJobRepository = indexingJobRepository;
		this.resourceOwnershipService = resourceOwnershipService;
		this.indexingJobNotificationPublisher = indexingJobNotificationPublisher;
	}

	@Transactional
	public SemanticSearchJobResponse submitSearch(UUID repositoryId, SemanticSearchRequest request) {
		CodeRepository repository = resourceOwnershipService.requireOwnedRepository(repositoryId);
		if (request.sourceFileId() != null) {
			resourceOwnershipService.requireOwnedSourceFile(request.sourceFileId());
		}

		IndexingJob job = new IndexingJob(repository, IndexingJobType.SEMANTIC_SEARCH);
		job.setStatus(IndexingJobStatus.QUEUED);
		job.setMaxAttempts(SEARCH_MAX_ATTEMPTS);

		Map<String, Object> payload = new LinkedHashMap<>();
		payload.put("query", request.query().trim());
		payload.put("top_k", request.topK() != null ? request.topK() : DEFAULT_TOP_K);
		if (request.minSimilarity() != null) {
			payload.put("min_similarity", request.minSimilarity());
		}
		if (request.chunkTypes() != null && !request.chunkTypes().isEmpty()) {
			List<String> normalizedTypes = new ArrayList<>();
			for (String chunkType : request.chunkTypes()) {
				if (chunkType == null || chunkType.isBlank()) {
					continue;
				}

				String normalizedType = chunkType.trim().toUpperCase(Locale.ROOT);
				if (!normalizedTypes.contains(normalizedType)) {
					normalizedTypes.add(normalizedType);
				}
			}
			if (!normalizedTypes.isEmpty()) {
				payload.put("chunk_types", List.copyOf(normalizedTypes));
			}
		}
		if (request.sourceFileId() != null) {
			payload.put("source_file_id", request.sourceFileId().toString());
		}
		job.setPayload(payload);

		IndexingJob savedJob = indexingJobRepository.saveAndFlush(job);
		indexingJobNotificationPublisher.notifyJobAvailable();
		return SemanticSearchJobResponse.from(savedJob);
	}

	@Transactional(readOnly = true)
	public SemanticSearchJobResponse getSearchResult(UUID repositoryId, UUID searchId) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);
		IndexingJob job = resourceOwnershipService.requireOwnedIndexingJob(searchId);
		if (!job.getRepository().getId().equals(repositoryId)
				|| job.getJobType() != IndexingJobType.SEMANTIC_SEARCH) {
			throw new ResourceNotFoundException("Search request not found.");
		}
		return SemanticSearchJobResponse.from(job);
	}
}
