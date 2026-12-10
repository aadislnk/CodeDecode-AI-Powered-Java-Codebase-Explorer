package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.SourceFile;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface SourceFileRepository extends JpaRepository<SourceFile, UUID> {

	List<SourceFile> findByRepository_IdAndRevisionOrderByPathAsc(UUID repositoryId, String revision);

	Optional<SourceFile> findByIdAndRepository_Owner_Id(UUID id, UUID ownerId);

	@Query("""
			SELECT sf
			FROM SourceFile sf
			LEFT JOIN FETCH sf.javaPackage jp
			WHERE sf.repositoryId = :repositoryId
			ORDER BY sf.path ASC
			""")
	List<SourceFile> findAllByRepositoryIdWithPackageOrderByPathAsc(@Param("repositoryId") UUID repositoryId);

	@Query("""
			SELECT sf
			FROM SourceFile sf
			LEFT JOIN FETCH sf.javaPackage jp
			WHERE sf.id = :fileId
			  AND sf.repositoryId = :repositoryId
			""")
	Optional<SourceFile> findByIdAndRepositoryIdWithPackage(
			@Param("fileId") UUID fileId,
			@Param("repositoryId") UUID repositoryId);
}
