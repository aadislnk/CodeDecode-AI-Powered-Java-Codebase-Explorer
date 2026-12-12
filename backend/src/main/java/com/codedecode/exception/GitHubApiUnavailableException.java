package com.codedecode.exception;

public class GitHubApiUnavailableException extends RuntimeException {

	public GitHubApiUnavailableException() {
		super("Unable to verify repository with GitHub right now. Please try again later.");
	}
}
