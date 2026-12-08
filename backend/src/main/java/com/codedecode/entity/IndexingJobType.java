package com.codedecode.entity;

import jakarta.persistence.EnumeratedValue;

public enum IndexingJobType {
	REPOSITORY_INDEX("repository_index"),
	QUESTION_ANSWER("question_answer"),
	SEMANTIC_SEARCH("semantic_search");

	@EnumeratedValue
	private final String databaseValue;

	IndexingJobType(String databaseValue) {
		this.databaseValue = databaseValue;
	}
}
