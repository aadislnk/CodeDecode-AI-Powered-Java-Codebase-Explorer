package com.codedecode.dto.graph;

import java.util.UUID;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.CodeClassKind;

public record DependencyGraphNodeResponse(
		UUID id,
		String qualifiedName,
		String simpleName,
		CodeClassKind kind,
		String sourceFilePath,
		Integer startLine,
		Integer endLine) {

	public static DependencyGraphNodeResponse from(CodeClass codeClass) {
		return new DependencyGraphNodeResponse(
				codeClass.getId(),
				codeClass.getQualifiedName(),
				codeClass.getSimpleName(),
				codeClass.getKind(),
				codeClass.getSourceFile().getPath(),
				codeClass.getStartLine(),
				codeClass.getEndLine());
	}
}
