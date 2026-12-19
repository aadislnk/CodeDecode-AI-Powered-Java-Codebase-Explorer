package com.codedecode.dto.conversation;

import java.time.Instant;
import java.util.UUID;
import com.codedecode.entity.Conversation;

public record ConversationResponse(
		UUID id,
		UUID repositoryId,
		String title,
		Instant createdAt,
		Instant updatedAt) {

	public static ConversationResponse from(Conversation conversation) {
		return new ConversationResponse(
				conversation.getId(),
				conversation.getRepositoryId(),
				conversation.getTitle(),
				conversation.getCreatedAt(),
				conversation.getUpdatedAt());
	}
}
