package com.codedecode.exception;

public class GitHubRepositoryNotAccessibleException extends RuntimeException {

	public GitHubRepositoryNotAccessibleException() {
		super("GitHub repository was not found or is not publicly accessible.");
	}
}
