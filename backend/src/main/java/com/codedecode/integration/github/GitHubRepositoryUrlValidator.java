package com.codedecode.integration.github;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.regex.Pattern;
import com.codedecode.exception.InvalidGitHubRepositoryUrlException;
import org.springframework.stereotype.Component;

@Component
public class GitHubRepositoryUrlValidator {

	private static final String GITHUB_HOST = "github.com";
	private static final Pattern OWNER_PATTERN =
			Pattern.compile("[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?");
	private static final Pattern REPOSITORY_PATTERN = Pattern.compile("[A-Za-z0-9._-]{1,100}");

	public GitHubRepositoryReference parseAndNormalize(String repositoryUrl) {
		if (repositoryUrl == null) {
			throw new InvalidGitHubRepositoryUrlException();
		}
		String trimmed = repositoryUrl.trim();
		if (trimmed.isEmpty()) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		URI uri;
		try {
			uri = new URI(trimmed);
		} catch (URISyntaxException exception) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		if (uri.isOpaque()
				|| !"https".equalsIgnoreCase(uri.getScheme())
				|| !GITHUB_HOST.equalsIgnoreCase(uri.getHost())
				|| !GITHUB_HOST.equalsIgnoreCase(uri.getRawAuthority())
				|| uri.getPort() != -1
				|| uri.getRawUserInfo() != null
				|| uri.getRawQuery() != null
				|| uri.getRawFragment() != null) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		String rawPath = uri.getRawPath();
		if (rawPath == null
				|| !rawPath.startsWith("/")
				|| rawPath.indexOf('%') >= 0
				|| rawPath.indexOf('\\') >= 0) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		while (rawPath.endsWith("/") && rawPath.length() > 1) {
			rawPath = rawPath.substring(0, rawPath.length() - 1);
		}

		String[] segments = rawPath.substring(1).split("/", -1);
		if (segments.length != 2) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		String owner = segments[0];
		String name = segments[1];
		if (name.toLowerCase(Locale.ROOT).endsWith(".git")) {
			name = name.substring(0, name.length() - 4);
		}

		if (!OWNER_PATTERN.matcher(owner).matches()
				|| !REPOSITORY_PATTERN.matcher(name).matches()
				|| ".".equals(name)
				|| "..".equals(name)) {
			throw new InvalidGitHubRepositoryUrlException();
		}

		String canonicalOwner = owner.toLowerCase(Locale.ROOT);
		String canonicalName = name.toLowerCase(Locale.ROOT);
		String fullName = canonicalOwner + "/" + canonicalName;
		String cloneUrl = "https://github.com/" + fullName + ".git";
		return new GitHubRepositoryReference(canonicalName, fullName, cloneUrl);
	}

	public record GitHubRepositoryReference(String name, String fullName, String cloneUrl) {
	}
}
