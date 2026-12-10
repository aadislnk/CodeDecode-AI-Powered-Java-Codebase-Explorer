package com.codedecode.entity;

import java.time.Instant;
import java.util.UUID;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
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

@Entity
@Table(
	name = "class_dependencies",
	uniqueConstraints = @UniqueConstraint(
		name = "uq_class_dependencies_source_target_kind",
		columnNames = {"source_class_id", "target_qualified_name", "dependency_kind"}
	)
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ClassDependency extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@Column(name = "source_class_id", nullable = false)
	private UUID sourceClassId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumns(value = {
		@JoinColumn(name = "source_class_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_class_dependencies_source_repository"))
	private CodeClass sourceClass;

	@Column(name = "target_class_id")
	private UUID targetClassId;

	@ManyToOne(fetch = FetchType.LAZY)
	@JoinColumns(value = {
		@JoinColumn(name = "target_class_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_class_dependencies_target_repository"))
	private CodeClass targetClass;

	@Column(name = "target_qualified_name", nullable = false, columnDefinition = "text")
	private String targetQualifiedName;

	@Enumerated(EnumType.STRING)
	@Column(name = "dependency_kind", nullable = false, columnDefinition = "text")
	private ClassDependencyKind dependencyKind;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
