package com.codedecode.entity;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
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
	name = "class_members",
	uniqueConstraints = @UniqueConstraint(
		name = "uq_class_members_class_kind_signature",
		columnNames = {"class_id", "member_kind", "signature"}
	)
)
@Getter
@Setter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ClassMember extends BaseEntity {

	@Column(name = "repository_id", nullable = false)
	private UUID repositoryId;

	@Column(name = "class_id", nullable = false)
	private UUID classId;

	@ManyToOne(fetch = FetchType.LAZY, optional = false)
	@JoinColumns(value = {
		@JoinColumn(name = "class_id", referencedColumnName = "id", insertable = false, updatable = false),
		@JoinColumn(name = "repository_id", referencedColumnName = "repository_id", insertable = false, updatable = false)
	}, foreignKey = @ForeignKey(name = "fk_class_members_class_repository"))
	private CodeClass codeClass;

	@Enumerated(EnumType.STRING)
	@Column(name = "member_kind", nullable = false, columnDefinition = "text")
	private ClassMemberKind memberKind;

	@Column(name = "name", nullable = false, columnDefinition = "text")
	private String name;

	@Column(name = "signature", nullable = false, columnDefinition = "text")
	private String signature;

	@Column(name = "field_type", columnDefinition = "text")
	private String fieldType;

	@Column(name = "return_type", columnDefinition = "text")
	private String returnType;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "parameters", nullable = false, columnDefinition = "jsonb")
	private List<Object> parameters = new ArrayList<>();

	@JdbcTypeCode(SqlTypes.ARRAY)
	@Column(name = "modifiers", nullable = false, columnDefinition = "text[]")
	private String[] modifiers = new String[0];

	@Column(name = "start_line")
	private Integer startLine;

	@Column(name = "end_line")
	private Integer endLine;

	@CreationTimestamp
	@Column(name = "created_at", nullable = false, updatable = false)
	private Instant createdAt;
}
