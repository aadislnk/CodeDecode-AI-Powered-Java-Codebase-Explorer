package com.codedecode.exception;

public class DuplicateActiveIndexingJobException extends RuntimeException {

	public DuplicateActiveIndexingJobException() {
		super("An indexing job is already queued or in progress for this repository.");
	}
}
