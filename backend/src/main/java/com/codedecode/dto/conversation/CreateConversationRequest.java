package com.codedecode.dto.conversation;

import jakarta.validation.constraints.Size;

public record CreateConversationRequest(
		@Size(max = 200)
		String title) {
}
