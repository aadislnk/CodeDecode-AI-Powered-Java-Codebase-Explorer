package com.codedecode.dto.explorer;

import java.util.UUID;
import com.codedecode.entity.ClassDependencyKind;
import com.codedecode.entity.CodeClassKind;

public record ClassDependencyDetailResponse(
		UUID dependencyId,
		UUID relatedClassId,
		String relatedClassQualifiedName,
		String relatedClassSimpleName,
		CodeClassKind relatedClassKind,
		ClassDependencyKind dependencyType) {
}
