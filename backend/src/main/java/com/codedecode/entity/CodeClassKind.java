package com.codedecode.entity;

import jakarta.persistence.EnumeratedValue;

public enum CodeClassKind {
	CLASS("class"),
	INTERFACE("interface"),
	ENUM("enum"),
	RECORD("record"),
	ANNOTATION("annotation");

	@EnumeratedValue
	private final String databaseValue;

	CodeClassKind(String databaseValue) {
		this.databaseValue = databaseValue;
	}
}
