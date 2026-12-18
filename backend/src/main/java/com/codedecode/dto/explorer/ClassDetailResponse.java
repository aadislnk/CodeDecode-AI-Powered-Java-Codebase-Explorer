package com.codedecode.dto.explorer;

import java.util.List;
import java.util.UUID;
import com.codedecode.entity.CodeClassKind;

public record ClassDetailResponse(
		UUID id,
		UUID repositoryId,
		String qualifiedName,
		String simpleName,
		CodeClassKind kind,
		List<String> modifiers,
		String superClassName,
		String packageName,
		UUID sourceFileId,
		String sourceFilePath,
		Integer startLine,
		Integer endLine,
		List<ClassMemberResponse> methods,
		List<ClassMemberResponse> constructors,
		List<ClassMemberResponse> fields,
		List<ClassDependencyDetailResponse> outgoingDependencies,
		List<ClassDependencyDetailResponse> incomingDependencies) {
}
