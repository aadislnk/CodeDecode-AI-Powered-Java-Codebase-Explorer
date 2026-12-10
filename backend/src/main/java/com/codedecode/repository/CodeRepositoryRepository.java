package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.CodeRepository;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface CodeRepositoryRepository extends JpaRepository<CodeRepository, UUID> {

	List<CodeRepository> findByOwner_IdOrderByCreatedAtDesc(UUID ownerId);

	Optional<CodeRepository> findByOwner_IdAndFullName(UUID ownerId, String fullName);

	Optional<CodeRepository> findByOwner_IdAndFullNameIgnoreCase(UUID ownerId, String fullName);

	Optional<CodeRepository> findByIdAndOwner_Id(UUID id, UUID ownerId);

	@Lock(LockModeType.PESSIMISTIC_WRITE)
	@Query("""
			SELECT r
			FROM CodeRepository r
			WHERE r.id = :repositoryId
			  AND r.owner.id = :ownerId
			""")
	Optional<CodeRepository> findByIdAndOwnerIdForUpdate(
			@Param("repositoryId") UUID repositoryId,
			@Param("ownerId") UUID ownerId);
}
