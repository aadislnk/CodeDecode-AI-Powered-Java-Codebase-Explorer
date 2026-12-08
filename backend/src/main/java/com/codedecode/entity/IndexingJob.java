package com.codedecode.entity;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.ForeignKey;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

@Entity
@Table(name = "indexing_jobs")
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class IndexingJob extends BaseEntity {

	public IndexingJob(CodeRepository repository, IndexingJobType jobType) {
		this.repository = repository;
		this.jobType = jobType;
	}

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumn(name = "repository_id", nullable = false, foreignKey = @ForeignKey(name = "fk_indexing_jobs_repository"))
	private CodeRepository repository;

	@Enumerated(EnumType.STRING)
	@Column(name = "job_type", nullable = false, columnDefinition = "text")
	private IndexingJobType jobType;

	@Enumerated(EnumType.STRING)
	@Column(name = "status", nullable = false, columnDefinition = "text")
	private IndexingJobStatus status = IndexingJobStatus.QUEUED;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "payload", nullable = false, columnDefinition = "jsonb")
	private Map<String, Object> payload = new LinkedHashMap<>();

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "result", columnDefinition = "jsonb")
	private Map<String, Object> result;

	@Column(name = "idempotency_key", columnDefinition = "text")
	private String idempotencyKey;

	@Column(name = "attempt_count", nullable = false)
	private int attemptCount;

	@Column(name = "max_attempts", nullable = false)
	private int maxAttempts = 5;

	@CreationTimestamp
	@Column(name = "available_at", nullable = false)
	private Instant availableAt;

	@Column(name = "claimed_by", columnDefinition = "text")
	private String claimedBy;

	@Column(name = "claim_token")
	private UUID claimToken;

	@Column(name = "lease_expires_at")
	private Instant leaseExpiresAt;

	@Column(name = "last_error", columnDefinition = "text")
	private String lastError;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;

	@UpdateTimestamp
	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	@Column(name = "started_at")
	private Instant startedAt;

	@Column(name = "completed_at")
	private Instant completedAt;
}
