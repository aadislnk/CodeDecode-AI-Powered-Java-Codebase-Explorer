package com.codedecode.dto.graph;

import java.util.UUID;
import com.codedecode.entity.ClassDependency;
import com.codedecode.entity.ClassDependencyKind;

public record DependencyGraphEdgeResponse(
		UUID id,
		UUID sourceClassId,
		UUID targetClassId,
		ClassDependencyKind dependencyType) {

	public static DependencyGraphEdgeResponse from(ClassDependency dependency) {
		return new DependencyGraphEdgeResponse(
				dependency.getId(),
				dependency.getSourceClassId(),
				dependency.getTargetClassId(),
				dependency.getDependencyKind());
	}
}
