package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.ClassMember;
import com.codedecode.entity.ClassMemberKind;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ClassMemberRepository extends JpaRepository<ClassMember, UUID> {

	Optional<ClassMember> findByIdAndCodeClass_SourceFile_Repository_Owner_Id(UUID id, UUID ownerId);

	List<ClassMember> findByClassIdAndMemberKindOrderByNameAsc(UUID classId, ClassMemberKind memberKind);

	@Query("""
			SELECT m
			FROM ClassMember m
			WHERE m.classId = :classId
			  AND m.repositoryId = :repositoryId
			ORDER BY m.startLine ASC NULLS LAST, m.memberKind ASC, m.name ASC, m.signature ASC
			""")
	List<ClassMember> findAllByClassIdAndRepositoryIdOrdered(
			@Param("classId") UUID classId,
			@Param("repositoryId") UUID repositoryId);
}
