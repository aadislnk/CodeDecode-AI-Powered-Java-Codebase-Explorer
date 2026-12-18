package com.codedecode.dto.explorer;

import java.util.List;
import java.util.UUID;

public record PagedClassListResponse(
		UUID repositoryId,
		int page,
		int size,
		long totalElements,
		int totalPages,
		List<ClassSummaryResponse> items) {
}
