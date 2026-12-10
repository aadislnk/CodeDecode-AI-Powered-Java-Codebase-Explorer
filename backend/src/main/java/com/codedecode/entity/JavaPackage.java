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

@Entity
@Table(
	name = "java_packages",
	uniqueConstraints = {
		@UniqueConstraint(name = "uq_java_packages_id_repository", columnNames = {"id", "repository_id"}),
		@UniqueConstraint(name = "uq_java_packages_repository_name", columnNames = {"repository_id", "package_name"})
	}
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class JavaPackage extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "repository_id", insertable = false, updatable = false, foreignKey = @ForeignKey(name = "fk_java_packages_repository"))
	private CodeRepository repository;

	@Column(name = "package_name", nullable = false, columnDefinition = "text")
	private String packageName;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
