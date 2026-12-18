package com.codedecode.dto.explorer;

import java.util.List;
import java.util.UUID;

public record RepositoryStructureResponse(
		UUID repositoryId,
		int totalPackages,
		int totalFiles,
		long totalClasses,
		List<PackageTreeNodeResponse> packages,
		List<SourceFileSummaryResponse> files) {
}
