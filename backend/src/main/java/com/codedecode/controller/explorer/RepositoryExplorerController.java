package com.codedecode.controller.explorer;

import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.explorer.ClassDetailResponse;
import com.codedecode.dto.explorer.ClassSortField;
import com.codedecode.dto.explorer.PagedClassListResponse;
import com.codedecode.dto.explorer.RepositoryStructureResponse;
import com.codedecode.entity.CodeClassKind;
import com.codedecode.service.RepositoryExplorerService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.data.domain.Sort;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/repositories/{repositoryId}")
public class RepositoryExplorerController {

	private final RepositoryExplorerService repositoryExplorerService;

	public RepositoryExplorerController(RepositoryExplorerService repositoryExplorerService) {
		this.repositoryExplorerService = repositoryExplorerService;
	}

	@GetMapping("/structure")
	public ResponseEntity<ApiResponse<RepositoryStructureResponse>> getRepositoryStructure(
			@PathVariable UUID repositoryId,
			@RequestParam(required = false) String packageName,
			@RequestParam(required = false) String pathQuery) {
		return ResponseEntity.ok(ApiResponse.success(
				"Repository structure retrieved successfully.",
				repositoryExplorerService.getRepositoryStructure(repositoryId, packageName, pathQuery)));
	}

	@GetMapping("/classes")
	public ResponseEntity<ApiResponse<PagedClassListResponse>> listClasses(
			@PathVariable UUID repositoryId,
			@RequestParam(required = false) String packageName,
			@RequestParam(required = false) CodeClassKind kind,
			@RequestParam(required = false) String query,
			@RequestParam(required = false, defaultValue = "0") @Min(0) int page,
			@RequestParam(required = false, defaultValue = "20") @Min(1) @Max(100) int size,
			@RequestParam(required = false, defaultValue = "QUALIFIED_NAME") ClassSortField sortBy,
			@RequestParam(required = false, defaultValue = "ASC") Sort.Direction sortDir) {
		return ResponseEntity.ok(ApiResponse.success(
				"Classes retrieved successfully.",
				repositoryExplorerService.listClasses(
						repositoryId, packageName, kind, query, page, size, sortBy, sortDir)));
	}

	@GetMapping("/classes/{classId}")
	public ResponseEntity<ApiResponse<ClassDetailResponse>> getClassDetails(
			@PathVariable UUID repositoryId,
			@PathVariable UUID classId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Class details retrieved successfully.",
				repositoryExplorerService.getClassDetails(repositoryId, classId)));
	}
}
