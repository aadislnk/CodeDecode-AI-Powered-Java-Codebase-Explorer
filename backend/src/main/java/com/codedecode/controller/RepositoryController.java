package com.codedecode.controller;

import java.util.List;
import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.repository.AddRepositoryRequest;
import com.codedecode.dto.repository.RepositoryResponse;
import com.codedecode.service.RepositoryService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/repositories")
public class RepositoryController {

	private final RepositoryService repositoryService;

	public RepositoryController(RepositoryService repositoryService) {
		this.repositoryService = repositoryService;
	}

	@PostMapping
	public ResponseEntity<ApiResponse<RepositoryResponse>> addRepository(
			@Valid @RequestBody AddRepositoryRequest request) {
		RepositoryResponse repository = repositoryService.addRepository(request);
		return ResponseEntity.status(HttpStatus.CREATED)
				.body(ApiResponse.success("Repository added successfully.", repository));
	}

	@GetMapping
	public ResponseEntity<ApiResponse<List<RepositoryResponse>>> listRepositories() {
		return ResponseEntity.ok(ApiResponse.success(
				"Repositories retrieved successfully.",
				repositoryService.listRepositories()));
	}

	@GetMapping("/{repositoryId}")
	public ResponseEntity<ApiResponse<RepositoryResponse>> getRepository(@PathVariable UUID repositoryId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Repository retrieved successfully.",
				repositoryService.getRepository(repositoryId)));
	}

	@DeleteMapping("/{repositoryId}")
	public ResponseEntity<ApiResponse<Void>> deleteRepository(@PathVariable UUID repositoryId) {
		repositoryService.deleteRepository(repositoryId);
		return ResponseEntity.ok(ApiResponse.<Void>success("Repository deleted successfully.", null));
	}
}
