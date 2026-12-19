package com.codedecode.dto.conversation;

import java.time.Instant;
import java.util.List;
import java.util.UUID;
import com.codedecode.entity.Message;
import com.codedecode.entity.MessageRole;

public record MessageResponse(
		UUID id,
		UUID conversationId,
		int messageIndex,
		MessageRole role,
		String content,
		List<Object> citations,
		UUID jobId,
		Instant createdAt) {

	public static MessageResponse from(Message message) {
		return new MessageResponse(
				message.getId(),
				message.getConversation().getId(),
				message.getMessageIndex(),
				message.getRole(),
				message.getContent(),
				List.copyOf(message.getCitations()),
				message.getJob() != null ? message.getJob().getId() : null,
				message.getCreatedAt());
	}
}
