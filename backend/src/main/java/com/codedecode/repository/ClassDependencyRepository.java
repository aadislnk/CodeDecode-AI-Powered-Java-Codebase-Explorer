package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.ClassDependency;
import com.codedecode.entity.ClassDependencyKind;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ClassDependencyRepository extends JpaRepository<ClassDependency, UUID> {

	Optional<ClassDependency> findByIdAndSourceClass_SourceFile_Repository_Owner_Id(UUID id, UUID ownerId);

	List<ClassDependency> findBySourceClassIdAndDependencyKind(UUID sourceClassId, ClassDependencyKind dependencyKind);

	List<ClassDependency> findByTargetClassId(UUID targetClassId);

	@Query("""
			SELECT d
			FROM ClassDependency d
			WHERE d.repositoryId = :repositoryId
			  AND d.targetClassId IS NOT NULL
			ORDER BY d.createdAt ASC, d.id ASC
			""")
	List<ClassDependency> findAllResolvedByRepositoryId(@Param("repositoryId") UUID repositoryId);

	@Query("""
			SELECT d
			FROM ClassDependency d
			JOIN FETCH d.targetClass tc
			WHERE d.repositoryId = :repositoryId
			  AND d.sourceClassId = :classId
			  AND d.targetClassId IS NOT NULL
			ORDER BY d.dependencyKind ASC, tc.qualifiedName ASC
			""")
	List<ClassDependency> findResolvedOutgoingWithTarget(
			@Param("repositoryId") UUID repositoryId,
			@Param("classId") UUID classId);

	@Query("""
			SELECT d
			FROM ClassDependency d
			JOIN FETCH d.sourceClass sc
			WHERE d.repositoryId = :repositoryId
			  AND d.targetClassId = :classId
			ORDER BY d.dependencyKind ASC, sc.qualifiedName ASC
			""")
	List<ClassDependency> findResolvedIncomingWithSource(
			@Param("repositoryId") UUID repositoryId,
			@Param("classId") UUID classId);
}
