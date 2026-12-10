package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.CodeClassKind;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface CodeClassRepository extends JpaRepository<CodeClass, UUID> {

	Optional<CodeClass> findBySourceFileIdAndQualifiedName(UUID sourceFileId, String qualifiedName);

	Optional<CodeClass> findByIdAndSourceFile_Repository_Owner_Id(UUID id, UUID ownerId);

	List<CodeClass> findByRepositoryIdAndQualifiedNameContaining(UUID repositoryId, String qualifiedNamePart);

	@Query("""
			SELECT c
			FROM CodeClass c
			JOIN FETCH c.sourceFile sf
			WHERE c.repositoryId = :repositoryId
			ORDER BY c.qualifiedName ASC
			""")
	List<CodeClass> findAllByRepositoryIdWithSourceFile(@Param("repositoryId") UUID repositoryId);

	@Query("""
			SELECT c
			FROM CodeClass c
			JOIN FETCH c.sourceFile sf
			LEFT JOIN FETCH sf.javaPackage jp
			WHERE c.id = :classId
			  AND c.repositoryId = :repositoryId
			""")
	Optional<CodeClass> findByIdAndRepositoryIdWithSourceFile(
			@Param("classId") UUID classId,
			@Param("repositoryId") UUID repositoryId);

	@Query("""
			SELECT c.sourceFileId AS sourceFileId, COUNT(c.id) AS classCount
			FROM CodeClass c
			WHERE c.repositoryId = :repositoryId
			GROUP BY c.sourceFileId
			""")
	List<SourceFileClassCount> countClassesBySourceFileId(@Param("repositoryId") UUID repositoryId);

	@Query(
			value = """
					SELECT c
					FROM CodeClass c
					JOIN FETCH c.sourceFile sf
					LEFT JOIN FETCH sf.javaPackage jp
					WHERE c.repositoryId = :repositoryId
					  AND (:packageName IS NULL OR jp.packageName = :packageName)
					  AND (:kind IS NULL OR c.kind = :kind)
					  AND (:queryPattern IS NULL
					       OR LOWER(c.simpleName) LIKE :queryPattern ESCAPE '\\'
					       OR LOWER(c.qualifiedName) LIKE :queryPattern ESCAPE '\\')
					""",
			countQuery = """
					SELECT COUNT(c.id)
					FROM CodeClass c
					JOIN c.sourceFile sf
					LEFT JOIN sf.javaPackage jp
					WHERE c.repositoryId = :repositoryId
					  AND (:packageName IS NULL OR jp.packageName = :packageName)
					  AND (:kind IS NULL OR c.kind = :kind)
					  AND (:queryPattern IS NULL
					       OR LOWER(c.simpleName) LIKE :queryPattern ESCAPE '\\'
					       OR LOWER(c.qualifiedName) LIKE :queryPattern ESCAPE '\\')
					""")
	Page<CodeClass> searchClasses(
			@Param("repositoryId") UUID repositoryId,
			@Param("packageName") String packageName,
			@Param("kind") CodeClassKind kind,
			@Param("queryPattern") String queryPattern,
			Pageable pageable);

	interface SourceFileClassCount {
		UUID getSourceFileId();

		long getClassCount();
	}
}
