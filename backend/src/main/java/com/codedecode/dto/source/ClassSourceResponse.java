package com.codedecode.dto.source;

import java.util.UUID;
import com.codedecode.entity.CodeClassKind;

public record ClassSourceResponse(
		UUID repositoryId,
		UUID classId,
		String qualifiedName,
		String simpleName,
		CodeClassKind kind,
		UUID sourceFileId,
		String path,
		String revision,
		String language,
		Integer startLine,
		Integer endLine,
		int totalLines,
		String content) {
}
