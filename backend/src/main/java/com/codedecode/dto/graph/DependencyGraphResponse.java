package com.codedecode.dto.graph;

import java.util.List;
import java.util.UUID;

public record DependencyGraphResponse(
		UUID repositoryId,
		int totalNodes,
		int totalEdges,
		boolean truncated,
		List<DependencyGraphNodeResponse> nodes,
		List<DependencyGraphEdgeResponse> edges) {
}
