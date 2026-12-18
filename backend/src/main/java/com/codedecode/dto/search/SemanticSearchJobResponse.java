package com.codedecode.dto.search;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import com.codedecode.entity.IndexingJob;

public record SemanticSearchJobResponse(
		UUID searchId,
		UUID repositoryId,
		String status,
		String query,
		Integer totalResults,
		List<Object> results,
		String error,
		Instant createdAt,
		Instant completedAt) {

	public static SemanticSearchJobResponse from(IndexingJob job) {
		Map<String, Object> payload = job.getPayload();
		String query = "";
		if (payload != null) {
			Object queryValue = payload.get("query");
			if (queryValue instanceof String) {
				query = (String) queryValue;
			}
		}

		Integer totalResults = null;
		List<Object> results = List.of();
		Map<String, Object> resultMap = job.getResult();
		if (resultMap != null) {
			Object countValue = resultMap.get("totalResults");
			if (countValue instanceof Number) {
				totalResults = ((Number) countValue).intValue();
			}
			Object resultsValue = resultMap.get("results");
			if (resultsValue instanceof List<?>) {
				List<?> rawResults = (List<?>) resultsValue;
				List<Object> copiedResults = new ArrayList<>(rawResults);
				results = List.copyOf(copiedResults);
				if (totalResults == null) {
					totalResults = results.size();
				}
			}
		}

		return new SemanticSearchJobResponse(
				job.getId(),
				job.getRepository().getId(),
				job.getStatus().name().toLowerCase(Locale.ROOT),
				query,
				totalResults,
				results,
				job.getLastError(),
				job.getCreatedAt(),
				job.getCompletedAt());
	}
}
