package com.codedecode.dto.explorer;

import java.util.List;
import java.util.UUID;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.CodeClassKind;

public record ClassSummaryResponse(
		UUID id,
		String qualifiedName,
		String simpleName,
		CodeClassKind kind,
		List<String> modifiers,
		String superClassName,
		String packageName,
		String sourceFilePath,
		Integer startLine,
		Integer endLine) {

	public static ClassSummaryResponse from(CodeClass codeClass) {
		String packageName = codeClass.getSourceFile().getJavaPackage() != null
				? codeClass.getSourceFile().getJavaPackage().getPackageName()
				: null;
		return new ClassSummaryResponse(
				codeClass.getId(),
				codeClass.getQualifiedName(),
				codeClass.getSimpleName(),
				codeClass.getKind(),
				List.of(codeClass.getModifiers()),
				codeClass.getSuperClassName(),
				packageName,
				codeClass.getSourceFile().getPath(),
				codeClass.getStartLine(),
				codeClass.getEndLine());
	}
}
