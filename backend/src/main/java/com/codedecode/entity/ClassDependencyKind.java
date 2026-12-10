package com.codedecode.entity;

import jakarta.persistence.EnumeratedValue;

public enum ClassDependencyKind {
	EXTENDS("extends"),
	IMPLEMENTS("implements"),
	IMPORTS("imports"),
	CALLS("calls"),
	INSTANTIATES("instantiates"),
	FIELD_TYPE("field_type"),
	PARAMETER_TYPE("parameter_type"),
	RETURN_TYPE("return_type"),
	ANNOTATION("annotation"),
	OTHER("other");

	@EnumeratedValue
	private final String databaseValue;

	ClassDependencyKind(String databaseValue) {
		this.databaseValue = databaseValue;
	}
}
