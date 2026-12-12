package com.codedecode.exception;

public class InvalidGitHubRepositoryUrlException extends RuntimeException {

	public InvalidGitHubRepositoryUrlException() {
		super("Provide an HTTPS GitHub repository URL in the form https://github.com/{owner}/{repository}.");
	}
}
