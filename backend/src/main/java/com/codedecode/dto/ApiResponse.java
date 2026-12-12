package com.codedecode.dto;

import java.time.Instant;
import java.util.List;

public record ApiResponse<T>(
		boolean success,
		String message,
		T data,
		Instant timestamp,
		List<ApiError> errors) {

	public ApiResponse {
		errors = errors == null ? List.of() : List.copyOf(errors);
	}

	public static <T> ApiResponse<T> success(T data) {
		return success("Request completed successfully.", data);
	}

	public static <T> ApiResponse<T> success(String message, T data) {
		return new ApiResponse<>(true, message, data, Instant.now(), List.of());
	}

	public static ApiResponse<Void> failure(String message, List<ApiError> errors) {
		return new ApiResponse<>(false, message, null, Instant.now(), errors);
	}
}
