package com.codedecode.dto.repository;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record AddRepositoryRequest(
		@NotBlank
		@Size(max = 2048)
		String repositoryUrl) {
}
