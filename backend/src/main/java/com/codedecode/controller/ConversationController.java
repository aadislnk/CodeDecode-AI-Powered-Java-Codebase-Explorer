package com.codedecode.controller;

import java.util.List;
import java.util.UUID;
import com.codedecode.dto.ApiResponse;
import com.codedecode.dto.conversation.ConversationDetailResponse;
import com.codedecode.dto.conversation.ConversationResponse;
import com.codedecode.dto.conversation.CreateConversationRequest;
import com.codedecode.dto.conversation.SubmitQuestionRequest;
import com.codedecode.dto.conversation.SubmitQuestionResponse;
import com.codedecode.service.ConversationService;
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
@RequestMapping("/api")
public class ConversationController {

	private final ConversationService conversationService;

	public ConversationController(ConversationService conversationService) {
		this.conversationService = conversationService;
	}

	@PostMapping("/repositories/{repositoryId}/conversations")
	public ResponseEntity<ApiResponse<ConversationResponse>> createConversation(
			@PathVariable UUID repositoryId,
			@Valid @RequestBody(required = false) CreateConversationRequest request) {
		ConversationResponse conversation = conversationService.createConversation(repositoryId, request);
		return ResponseEntity.status(HttpStatus.CREATED)
				.body(ApiResponse.success("Conversation created successfully.", conversation));
	}

	@GetMapping("/repositories/{repositoryId}/conversations")
	public ResponseEntity<ApiResponse<List<ConversationResponse>>> listConversations(
			@PathVariable UUID repositoryId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Conversations retrieved successfully.",
				conversationService.listConversations(repositoryId)));
	}

	@GetMapping("/conversations/{conversationId}")
	public ResponseEntity<ApiResponse<ConversationDetailResponse>> getConversation(
			@PathVariable UUID conversationId) {
		return ResponseEntity.ok(ApiResponse.success(
				"Conversation retrieved successfully.",
				conversationService.getConversation(conversationId)));
	}

	@PostMapping("/conversations/{conversationId}/messages")
	public ResponseEntity<ApiResponse<SubmitQuestionResponse>> submitQuestion(
			@PathVariable UUID conversationId,
			@Valid @RequestBody SubmitQuestionRequest request) {
		SubmitQuestionResponse response = conversationService.submitQuestion(conversationId, request);
		return ResponseEntity.status(HttpStatus.ACCEPTED)
				.body(ApiResponse.success("Question submitted successfully.", response));
	}
}
