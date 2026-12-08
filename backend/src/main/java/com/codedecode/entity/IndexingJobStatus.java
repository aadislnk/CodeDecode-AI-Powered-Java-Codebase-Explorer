package com.codedecode.entity;

import jakarta.persistence.EnumeratedValue;

public enum IndexingJobStatus {
	QUEUED("queued"),
	PROCESSING("processing"),
	RETRY_WAIT("retry_wait"),
	SUCCEEDED("succeeded"),
	FAILED("failed"),
	CANCELLED("cancelled");

	@EnumeratedValue
	private final String databaseValue;

	IndexingJobStatus(String databaseValue) {
		this.databaseValue = databaseValue;
	}
}
