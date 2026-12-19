package com.codedecode.service;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.UUID;
import com.codedecode.dto.graph.DependencyDirection;
import com.codedecode.dto.graph.DependencyGraphEdgeResponse;
import com.codedecode.dto.graph.DependencyGraphNodeResponse;
import com.codedecode.dto.graph.DependencyGraphResponse;
import com.codedecode.entity.ClassDependency;
import com.codedecode.entity.ClassDependencyKind;
import com.codedecode.entity.CodeClass;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.repository.ClassDependencyRepository;
import com.codedecode.repository.CodeClassRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class DependencyGraphService {

	public static final int DEFAULT_MAX_NODES = 200;

	private final ResourceOwnershipService resourceOwnershipService;
	private final CodeClassRepository codeClassRepository;
	private final ClassDependencyRepository classDependencyRepository;

	public DependencyGraphService(
			ResourceOwnershipService resourceOwnershipService,
			CodeClassRepository codeClassRepository,
			ClassDependencyRepository classDependencyRepository) {
		this.resourceOwnershipService = resourceOwnershipService;
		this.codeClassRepository = codeClassRepository;
		this.classDependencyRepository = classDependencyRepository;
	}

	@Transactional(readOnly = true)
	public DependencyGraphResponse getDependencyGraph(
			UUID repositoryId,
			Set<ClassDependencyKind> dependencyTypes,
			UUID startClassId,
			DependencyDirection direction,
			Integer maxDepth,
			Integer maxNodes) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);

		int effectiveMaxNodes = maxNodes != null ? maxNodes : DEFAULT_MAX_NODES;
		DependencyDirection effectiveDirection = direction != null ? direction : DependencyDirection.BOTH;
		Set<ClassDependencyKind> typeFilter = dependencyTypes != null ? dependencyTypes : Set.of();

		List<CodeClass> allClasses = codeClassRepository.findAllByRepositoryIdWithSourceFile(repositoryId);
		Map<UUID, CodeClass> classesById = new LinkedHashMap<>();
		for (CodeClass codeClass : allClasses) {
			classesById.putIfAbsent(codeClass.getId(), codeClass);
		}

		List<ClassDependency> filteredDependencies = new ArrayList<>();
		for (ClassDependency dependency : classDependencyRepository.findAllResolvedByRepositoryId(repositoryId)) {
			if (!typeFilter.isEmpty() && !typeFilter.contains(dependency.getDependencyKind())) {
				continue;
			}
			if (!classesById.containsKey(dependency.getSourceClassId())
					|| !classesById.containsKey(dependency.getTargetClassId())) {
				continue;
			}
			filteredDependencies.add(dependency);
		}

		if (startClassId != null) {
			return buildSubgraph(
					repositoryId,
					startClassId,
					effectiveDirection,
					maxDepth,
					effectiveMaxNodes,
					classesById,
					filteredDependencies);
		}

		return buildRepositoryGraph(
				repositoryId,
				effectiveMaxNodes,
				allClasses,
				filteredDependencies);
	}

	private static DependencyGraphResponse buildRepositoryGraph(
			UUID repositoryId,
			int maxNodes,
			List<CodeClass> allClasses,
			List<ClassDependency> filteredDependencies) {
		boolean truncated = allClasses.size() > maxNodes;
		Set<UUID> includedNodeIds = new LinkedHashSet<>();
		List<DependencyGraphNodeResponse> nodes = new ArrayList<>();

		for (CodeClass codeClass : allClasses) {
			if (includedNodeIds.size() >= maxNodes) {
				break;
			}
			if (includedNodeIds.add(codeClass.getId())) {
				nodes.add(DependencyGraphNodeResponse.from(codeClass));
			}
		}

		List<DependencyGraphEdgeResponse> edges = new ArrayList<>();
		for (ClassDependency dependency : filteredDependencies) {
			if (includedNodeIds.contains(dependency.getSourceClassId())
					&& includedNodeIds.contains(dependency.getTargetClassId())) {
				edges.add(DependencyGraphEdgeResponse.from(dependency));
			}
		}

		return new DependencyGraphResponse(
				repositoryId,
				nodes.size(),
				edges.size(),
				truncated,
				nodes,
				List.copyOf(edges));
	}

	private static DependencyGraphResponse buildSubgraph(
			UUID repositoryId,
			UUID startClassId,
			DependencyDirection direction,
			Integer maxDepth,
			int maxNodes,
			Map<UUID, CodeClass> classesById,
			List<ClassDependency> filteredDependencies) {
		if (!classesById.containsKey(startClassId)) {
			throw new ResourceNotFoundException("Starting class not found.");
		}

		Map<UUID, List<ClassDependency>> outgoingBySource = new HashMap<>();
		Map<UUID, List<ClassDependency>> incomingByTarget = new HashMap<>();
		for (ClassDependency dependency : filteredDependencies) {
			List<ClassDependency> outgoingEdges = outgoingBySource.get(dependency.getSourceClassId());
			if (outgoingEdges == null) {
				outgoingEdges = new ArrayList<>();
				outgoingBySource.put(dependency.getSourceClassId(), outgoingEdges);
			}
			outgoingEdges.add(dependency);

			List<ClassDependency> incomingEdges = incomingByTarget.get(dependency.getTargetClassId());
			if (incomingEdges == null) {
				incomingEdges = new ArrayList<>();
				incomingByTarget.put(dependency.getTargetClassId(), incomingEdges);
			}
			incomingEdges.add(dependency);
		}

		int effectiveMaxDepth = maxDepth != null ? maxDepth : Integer.MAX_VALUE;
		Set<UUID> visitedNodeIds = new LinkedHashSet<>();
		Map<UUID, ClassDependency> includedEdges = new LinkedHashMap<>();
		Queue<TraversalStep> queue = new ArrayDeque<>();
		boolean truncated = false;

		visitedNodeIds.add(startClassId);
		queue.add(new TraversalStep(startClassId, 0));

		while (!queue.isEmpty()) {
			TraversalStep current = queue.poll();
			if (current.depth() >= effectiveMaxDepth) {
				continue;
			}

			if (direction == DependencyDirection.OUTGOING || direction == DependencyDirection.BOTH) {
				for (ClassDependency edge : outgoingBySource.getOrDefault(current.classId(), List.of())) {
					UUID neighborId = edge.getTargetClassId();
					if (!visitNeighbor(
							neighborId,
							current.depth(),
							edge,
							maxNodes,
							visitedNodeIds,
							includedEdges,
							queue)) {
						truncated = true;
					}
				}
			}

			if (direction == DependencyDirection.INCOMING || direction == DependencyDirection.BOTH) {
				for (ClassDependency edge : incomingByTarget.getOrDefault(current.classId(), List.of())) {
					UUID neighborId = edge.getSourceClassId();
					if (!visitNeighbor(
							neighborId,
							current.depth(),
							edge,
							maxNodes,
							visitedNodeIds,
							includedEdges,
							queue)) {
						truncated = true;
					}
				}
			}
		}

		List<DependencyGraphNodeResponse> nodes = new ArrayList<>();
		for (UUID classId : visitedNodeIds) {
			nodes.add(DependencyGraphNodeResponse.from(classesById.get(classId)));
		}

		List<DependencyGraphEdgeResponse> edges = new ArrayList<>();
		for (ClassDependency dependency : includedEdges.values()) {
			edges.add(DependencyGraphEdgeResponse.from(dependency));
		}

		return new DependencyGraphResponse(
				repositoryId,
				nodes.size(),
				edges.size(),
				truncated,
				List.copyOf(nodes),
				List.copyOf(edges));
	}

	private static boolean visitNeighbor(
			UUID neighborId,
			int currentDepth,
			ClassDependency edge,
			int maxNodes,
			Set<UUID> visitedNodeIds,
			Map<UUID, ClassDependency> includedEdges,
			Queue<TraversalStep> queue) {
		if (visitedNodeIds.contains(neighborId)) {
			includedEdges.putIfAbsent(edge.getId(), edge);
			return true;
		}
		if (visitedNodeIds.size() >= maxNodes) {
			return false;
		}
		visitedNodeIds.add(neighborId);
		includedEdges.putIfAbsent(edge.getId(), edge);
		queue.add(new TraversalStep(neighborId, currentDepth + 1));
		return true;
	}

	private record TraversalStep(UUID classId, int depth) {
	}
}
