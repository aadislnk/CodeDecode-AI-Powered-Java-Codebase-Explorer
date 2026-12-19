package com.codedecode.dto.conversation;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record SubmitQuestionRequest(
		@NotBlank
		@Size(max = 4000)
		String question) {
}
