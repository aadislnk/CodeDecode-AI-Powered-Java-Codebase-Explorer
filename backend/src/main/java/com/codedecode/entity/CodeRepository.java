package com.codedecode.entity;

import java.time.Instant;
import java.util.UUID;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.ForeignKey;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

@Entity
@Table(
	name = "repositories",
	uniqueConstraints = {
		@UniqueConstraint(name = "uq_repositories_id_owner", columnNames = {"id", "owner_user_id"}),
		@UniqueConstraint(name = "uq_repositories_owner_full_name", columnNames = {"owner_user_id", "full_name"})
	}
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CodeRepository extends BaseEntity {

	public CodeRepository(UserEntity owner, String name, String fullName, String cloneUrl) {
		this.owner = owner;
		this.name = name;
		this.fullName = fullName;
		this.cloneUrl = cloneUrl;
	}

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "owner_user_id", nullable = false, foreignKey = @ForeignKey(name = "fk_repositories_owner"))
	private UserEntity owner;

	@Column(name = "owner_user_id", nullable = false, insertable = false, updatable = false)
	private UUID ownerUserId;

	@Column(name = "name", nullable = false, columnDefinition = "text")
	private String name;

	@Column(name = "full_name", nullable = false, columnDefinition = "text")
	private String fullName;

	@Column(name = "clone_url", nullable = false, columnDefinition = "text")
	private String cloneUrl;

	@Column(name = "default_branch", columnDefinition = "text")
	private String defaultBranch;

	@Column(name = "last_indexed_revision", columnDefinition = "text")
	private String lastIndexedRevision;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;

	@UpdateTimestamp
	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;
}
