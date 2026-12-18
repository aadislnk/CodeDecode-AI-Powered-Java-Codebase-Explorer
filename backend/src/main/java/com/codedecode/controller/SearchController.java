package com.codedecode.controller;

import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.search.SemanticSearchJobResponse;
import com.codedecode.dto.search.SemanticSearchRequest;
import com.codedecode.service.SearchService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/repositories/{repositoryId}/search")
public class SearchController {

	private final SearchService searchService;

	public SearchController(SearchService searchService) {
		this.searchService = searchService;
	}

	@PostMapping
	public ResponseEntity<ApiResponse<SemanticSearchJobResponse>> submitSearch(
			@PathVariable UUID repositoryId,
			@Valid @RequestBody SemanticSearchRequest request) {
		SemanticSearchJobResponse response = searchService.submitSearch(repositoryId, request);
		return ResponseEntity.status(HttpStatus.ACCEPTED)
				.body(ApiResponse.success("Semantic search queued.", response));
	}

	@GetMapping("/{searchId}")
	public ResponseEntity<ApiResponse<SemanticSearchJobResponse>> getSearchResult(
			@PathVariable UUID repositoryId,
			@PathVariable UUID searchId) {
		SemanticSearchJobResponse response = searchService.getSearchResult(repositoryId, searchId);
		return ResponseEntity.ok(ApiResponse.success("Semantic search status retrieved.", response));
	}
}
