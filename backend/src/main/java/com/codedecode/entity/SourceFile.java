package com.codedecode.entity;

import java.time.Instant;
import java.util.UUID;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.ForeignKey;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.JoinColumns;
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
	name = "source_files",
	uniqueConstraints = {
		@UniqueConstraint(name = "uq_source_files_repository_revision_path", columnNames = {"repository_id", "revision", "path"}),
		@UniqueConstraint(name = "uq_source_files_id_repository", columnNames = {"id", "repository_id"})
	}
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class SourceFile extends BaseEntity {

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "repository_id", nullable = false, foreignKey = @ForeignKey(name = "fk_source_files_repository"))
	private CodeRepository repository;

	@Column(name = "repository_id", nullable = false, insertable = false, updatable = false)
	private UUID repositoryId;

	@Column(name = "revision", nullable = false, columnDefinition = "text")
	private String revision;

	@Column(name = "path", nullable = false, columnDefinition = "text")
	private String path;

	@Column(name = "content_hash", columnDefinition = "text")
	private String contentHash;

	@Column(name = "language", columnDefinition = "text")
	private String language;

	@Column(name = "size_bytes")
	private Long sizeBytes;

	@Column(name = "package_id")
	private UUID packageId;

	@ManyToOne(fetch = FetchType.LAZY)
	@JoinColumns(value = {
		@JoinColumn(name = "package_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_source_files_package_repository"))
	private JavaPackage javaPackage;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;

	@UpdateTimestamp
	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;
}
