package com.codedecode.dto.explorer;

public enum ClassSortField {
	QUALIFIED_NAME("qualifiedName"),
	SIMPLE_NAME("simpleName"),
	KIND("kind"),
	START_LINE("startLine");

	private final String propertyName;

	ClassSortField(String propertyName) {
		this.propertyName = propertyName;
	}

	public String propertyName() {
		return propertyName;
	}
}
