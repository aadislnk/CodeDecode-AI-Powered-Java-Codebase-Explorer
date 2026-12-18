package com.codedecode.dto.explorer;

import java.util.List;

public record PackageTreeNodeResponse(
		String name,
		String fullPackageName,
		int fileCount,
		int classCount,
		List<PackageTreeNodeResponse> children) {
}
