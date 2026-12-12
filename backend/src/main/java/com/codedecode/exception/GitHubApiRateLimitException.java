package com.codedecode.exception;

public class GitHubApiRateLimitException extends RuntimeException {

	public GitHubApiRateLimitException() {
		super("GitHub API rate limit exceeded. Please try again later.");
	}
}
