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
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.CreationTimestamp;

@Entity
@Table(
	name = "code_embeddings",
	uniqueConstraints = @UniqueConstraint(
		name = "uq_code_embeddings_chunk_model",
		columnNames = {"code_chunk_id", "embedding_model"}
	)
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CodeEmbedding extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@Column(name = "code_chunk_id", nullable = false)
	private UUID codeChunkId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumns(value = {
		@JoinColumn(name = "code_chunk_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_code_embeddings_chunk_repository"))
	private CodeChunk codeChunk;

	@Column(name = "embedding_model", nullable = false, columnDefinition = "text")
	private String embeddingModel;

	@Column(name = "embedding_dimension", nullable = false)
	private short embeddingDimension;

	@JdbcTypeCode(SqlTypes.VECTOR)
	@Column(name = "embedding", nullable = false, columnDefinition = "vector")
	private float[] embedding;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
