package com.codedecode.security;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.Objects;
import java.util.UUID;
import javax.crypto.SecretKey;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.io.Decoders;
import io.jsonwebtoken.io.DecodingException;
import io.jsonwebtoken.security.Keys;

@Service
public class JwtService {

	private final SecretKey signingKey;
	private final long expirationMillis;

	public JwtService(
			@Value("${app.jwt.secret}") String secret,
			@Value("${app.jwt.expiration-ms}") long expirationMillis) {
		this.signingKey = Keys.hmacShaKeyFor(resolveSecretBytes(secret));
		if (expirationMillis <= 0) {
			throw new IllegalArgumentException("JWT_EXPIRATION_MS must be greater than zero.");
		}
		this.expirationMillis = expirationMillis;
	}

	private static byte[] resolveSecretBytes(String secret) {
		String trimmed = secret == null ? "" : secret.trim();
		try {
			byte[] decoded = Decoders.BASE64.decode(trimmed);
			if (decoded.length >= 32) {
				return decoded;
			}
		} catch (DecodingException ignored) {
			// Fall back to raw UTF-8 bytes when JWT_SECRET is a plain-text passphrase.
		}
		return trimmed.getBytes(StandardCharsets.UTF_8);
	}

	public String generateToken(UUID userId, String email) {
		Instant now = Instant.now();
		return Jwts.builder()
				.subject(email)
				.claim("userId", userId.toString())
				.issuedAt(Date.from(now))
				.expiration(Date.from(now.plusMillis(expirationMillis)))
				.signWith(signingKey)
				.compact();
	}

	public Claims extractClaims(String token) {
		return Jwts.parser()
				.verifyWith(signingKey)
				.build()
				.parseSignedClaims(token)
				.getPayload();
	}

	public boolean isTokenValid(Claims claims, UUID userId, String email) {
		return claims.getExpiration() != null
				&& claims.getExpiration().after(new Date())
				&& Objects.equals(claims.getSubject(), email)
				&& Objects.equals(claims.get("userId", String.class), userId.toString());
	}
}
