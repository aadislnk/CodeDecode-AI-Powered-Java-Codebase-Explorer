package com.codedecode.entity;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.CreationTimestamp;

@Entity
@Table(
	name = "code_chunks",
	uniqueConstraints = {
		@UniqueConstraint(name = "uq_code_chunks_source_file_index", columnNames = {"source_file_id", "chunk_index"}),
		@UniqueConstraint(name = "uq_code_chunks_id_repository", columnNames = {"id", "repository_id"})
	}
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CodeChunk extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@Column(name = "source_file_id", nullable = false)
	private UUID sourceFileId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumns(value = {
		@JoinColumn(name = "source_file_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_code_chunks_source_file_repository"))
	private SourceFile sourceFile;

	@Column(name = "class_id")
	private UUID classId;

	@ManyToOne(fetch = FetchType.LAZY)
	@JoinColumns(value = {
		@JoinColumn(name = "class_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_code_chunks_class_repository"))
	private CodeClass codeClass;

	@Column(name = "chunk_index", nullable = false)
	private int chunkIndex;

	@Column(name = "content", nullable = false, columnDefinition = "text")
	private String content;

	@Column(name = "content_hash", columnDefinition = "text")
	private String contentHash;

	@Column(name = "start_line")
	private Integer startLine;

	@Column(name = "end_line")
	private Integer endLine;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "metadata", nullable = false, columnDefinition = "jsonb")
	private Map<String, Object> metadata = new LinkedHashMap<>();

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
