package com.codedecode.dto.source;

import java.util.UUID;

public record FileSourceResponse(
		UUID repositoryId,
		UUID sourceFileId,
		String path,
		String revision,
		String language,
		Integer startLine,
		Integer endLine,
		int totalLines,
		String content) {
}
