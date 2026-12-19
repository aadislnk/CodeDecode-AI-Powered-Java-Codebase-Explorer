package com.codedecode.dto.conversation;

import java.time.Instant;
import java.util.List;
import java.util.UUID;
import com.codedecode.entity.Conversation;

public record ConversationDetailResponse(
		UUID id,
		UUID repositoryId,
		String title,
		Instant createdAt,
		Instant updatedAt,
		List<MessageResponse> messages) {

	public static ConversationDetailResponse from(Conversation conversation, List<MessageResponse> messages) {
		return new ConversationDetailResponse(
				conversation.getId(),
				conversation.getRepositoryId(),
				conversation.getTitle(),
				conversation.getCreatedAt(),
				conversation.getUpdatedAt(),
				messages);
	}
}
