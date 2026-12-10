package com.codedecode.entity;

import jakarta.persistence.EnumeratedValue;

public enum ClassMemberKind {
	METHOD("method"),
	FIELD("field"),
	CONSTRUCTOR("constructor");

	@EnumeratedValue
	private final String databaseValue;

	ClassMemberKind(String databaseValue) {
		this.databaseValue = databaseValue;
	}
}
