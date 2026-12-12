package com.codedecode.exception;

public class DuplicateRepositoryException extends RuntimeException {

	public DuplicateRepositoryException() {
		super("This GitHub repository has already been added to your account.");
	}
}
