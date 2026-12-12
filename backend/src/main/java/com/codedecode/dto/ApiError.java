package com.codedecode.dto;

public record ApiError(String code, String field, String message) {
}
