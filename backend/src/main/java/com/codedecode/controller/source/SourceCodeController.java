package com.codedecode.controller.source;

import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.source.ClassSourceResponse;
import com.codedecode.dto.source.FileSourceResponse;
import com.codedecode.service.SourceCodeRetrievalService;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/repositories/{repositoryId}")
public class SourceCodeController {

	private final SourceCodeRetrievalService sourceCodeRetrievalService;

	public SourceCodeController(SourceCodeRetrievalService sourceCodeRetrievalService) {
		this.sourceCodeRetrievalService = sourceCodeRetrievalService;
	}

	@GetMapping("/files/{fileId}/source")
	public ResponseEntity<ApiResponse<FileSourceResponse>> getFileSource(
			@PathVariable UUID repositoryId,
			@PathVariable UUID fileId,
			@RequestParam(required = false) Integer startLine,
			@RequestParam(required = false) Integer endLine) {
		return ResponseEntity.ok(ApiResponse.success(
				"File source retrieved successfully.",
				sourceCodeRetrievalService.getFileSource(repositoryId, fileId, startLine, endLine)));
	}

	@GetMapping("/classes/{classId}/source")
	public ResponseEntity<ApiResponse<ClassSourceResponse>> getClassSource(
			@PathVariable UUID repositoryId,
			@PathVariable UUID classId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Class source retrieved successfully.",
				sourceCodeRetrievalService.getClassSource(repositoryId, classId)));
	}
}
