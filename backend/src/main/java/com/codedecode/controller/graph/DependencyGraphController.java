package com.codedecode.controller.graph;

import java.util.Set;
import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.graph.DependencyDirection;
import com.codedecode.dto.graph.DependencyGraphResponse;
import com.codedecode.entity.ClassDependencyKind;
import com.codedecode.service.DependencyGraphService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/repositories/{repositoryId}/dependency-graph")
public class DependencyGraphController {

	private final DependencyGraphService dependencyGraphService;

	public DependencyGraphController(DependencyGraphService dependencyGraphService) {
		this.dependencyGraphService = dependencyGraphService;
	}

	@GetMapping
	public ResponseEntity<ApiResponse<DependencyGraphResponse>> getDependencyGraph(
			@PathVariable UUID repositoryId,
			@RequestParam(required = false) Set<ClassDependencyKind> dependencyType,
			@RequestParam(required = false) UUID startClassId,
			@RequestParam(required = false, defaultValue = "BOTH") DependencyDirection direction,
			@RequestParam(required = false) @Min(0) @Max(20) Integer maxDepth,
			@RequestParam(required = false) @Min(1) @Max(1000) Integer maxNodes) {
		DependencyGraphResponse graph = dependencyGraphService.getDependencyGraph(
				repositoryId, dependencyType, startClassId, direction, maxDepth, maxNodes);
		return ResponseEntity.ok(ApiResponse.success("Dependency graph retrieved successfully.", graph));
	}
}
