package com.codedecode.controller;

import java.util.List;
import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.indexing.IndexingJobResponse;
import com.codedecode.service.IndexingJobService;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class IndexingJobController {

	private final IndexingJobService indexingJobService;

	public IndexingJobController(IndexingJobService indexingJobService) {
		this.indexingJobService = indexingJobService;
	}

	@PostMapping("/repositories/{repositoryId}/jobs")
	public ResponseEntity<ApiResponse<IndexingJobResponse>> createIndexingJob(
			@PathVariable UUID repositoryId) {
		IndexingJobResponse job = indexingJobService.createIndexingJob(repositoryId);
		return ResponseEntity.status(HttpStatus.CREATED)
				.body(ApiResponse.success("Indexing job queued successfully.", job));
	}

	@GetMapping("/repositories/{repositoryId}/jobs")
	public ResponseEntity<ApiResponse<List<IndexingJobResponse>>> listIndexingJobs(
			@PathVariable UUID repositoryId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Indexing jobs retrieved successfully.",
				indexingJobService.listIndexingJobs(repositoryId)));
	}

	@GetMapping("/jobs/{jobId}")
	public ResponseEntity<ApiResponse<IndexingJobResponse>> getIndexingJob(@PathVariable UUID jobId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Indexing job retrieved successfully.",
				indexingJobService.getIndexingJob(jobId)));
	}

	@PostMapping("/jobs/{jobId}/cancel")
	public ResponseEntity<ApiResponse<IndexingJobResponse>> cancelIndexingJob(@PathVariable UUID jobId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Indexing job cancelled successfully.",
				indexingJobService.cancelIndexingJob(jobId)));
	}

	@PostMapping("/jobs/{jobId}/retry")
	public ResponseEntity<ApiResponse<IndexingJobResponse>> retryIndexingJob(@PathVariable UUID jobId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Indexing job queued for retry successfully.",
				indexingJobService.retryIndexingJob(jobId)));
	}
}
