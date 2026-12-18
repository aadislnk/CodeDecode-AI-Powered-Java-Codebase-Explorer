package com.codedecode.dto.explorer;

import java.util.UUID;

public record SourceFileSummaryResponse(
		UUID id,
		String path,
		String revision,
		String packageName,
		Long sizeBytes,
		long classCount) {
}
