package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.JavaPackage;
import org.springframework.data.jpa.repository.JpaRepository;

public interface JavaPackageRepository extends JpaRepository<JavaPackage, UUID> {

	Optional<JavaPackage> findByRepositoryIdAndPackageName(UUID repositoryId, String packageName);

	Optional<JavaPackage> findByIdAndRepository_Owner_Id(UUID id, UUID ownerId);

	List<JavaPackage> findByRepositoryIdOrderByPackageNameAsc(UUID repositoryId);
}
