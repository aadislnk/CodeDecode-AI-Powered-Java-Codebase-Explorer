package com.codedecode.dto.search;

import java.util.Set;
import java.util.UUID;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record SemanticSearchRequest(
		@NotBlank
		@Size(max = 1000)
		String query,
		@Min(1)
		@Max(50)
		Integer topK,
		@DecimalMin("-1.0")
		@DecimalMax("1.0")
		Double minSimilarity,
		Set<String> chunkTypes,
		UUID sourceFileId) {
}
