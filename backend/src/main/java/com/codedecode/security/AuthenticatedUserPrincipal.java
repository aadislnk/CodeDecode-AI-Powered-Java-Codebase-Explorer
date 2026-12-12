package com.codedecode.security;

import java.util.Collection;
import java.util.List;
import java.util.UUID;
import com.codedecode.entity.UserEntity;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

public final class AuthenticatedUserPrincipal implements UserDetails {

	private static final List<GrantedAuthority> AUTHORITIES =
			List.of(new SimpleGrantedAuthority("ROLE_USER"));

	private final UUID userId;
	private final String email;
	private final String displayName;
	private final String passwordHash;

	public AuthenticatedUserPrincipal(UserEntity user) {
		this.userId = user.getId();
		this.email = user.getEmail();
		this.displayName = user.getDisplayName();
		this.passwordHash = user.getPasswordHash();
	}

	public UUID getUserId() {
		return userId;
	}

	public String getEmail() {
		return email;
	}

	public String getDisplayName() {
		return displayName;
	}

	@Override
	public Collection<? extends GrantedAuthority> getAuthorities() {
		return AUTHORITIES;
	}

	@Override
	public String getPassword() {
		return passwordHash == null ? "!" : passwordHash;
	}

	@Override
	public String getUsername() {
		return email;
	}
}
