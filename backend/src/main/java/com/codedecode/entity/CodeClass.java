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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.CreationTimestamp;

@Entity
@Table(
	name = "classes",
	uniqueConstraints = {
		@UniqueConstraint(name = "uq_classes_source_file_qualified_name", columnNames = {"source_file_id", "qualified_name"}),
		@UniqueConstraint(name = "uq_classes_id_repository", columnNames = {"id", "repository_id"})
	}
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CodeClass extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@Column(name = "source_file_id", nullable = false)
	private UUID sourceFileId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumns(value = {
		@JoinColumn(name = "source_file_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_classes_source_file_repository"))
	private SourceFile sourceFile;

	@Column(name = "qualified_name", nullable = false, columnDefinition = "text")
	private String qualifiedName;

	@Column(name = "simple_name", nullable = false, columnDefinition = "text")
	private String simpleName;

	@Enumerated(EnumType.STRING)
	@Column(name = "kind", nullable = false, columnDefinition = "text")
	private CodeClassKind kind;

	@JdbcTypeCode(SqlTypes.ARRAY)
	@Column(name = "modifiers", nullable = false, columnDefinition = "text[]")
	private String[] modifiers = new String[0];

	@Column(name = "super_class_name", columnDefinition = "text")
	private String superClassName;

	@Column(name = "start_line")
	private Integer startLine;

	@Column(name = "end_line")
	private Integer endLine;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
