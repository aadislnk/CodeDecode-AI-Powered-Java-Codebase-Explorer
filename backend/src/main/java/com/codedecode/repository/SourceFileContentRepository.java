package com.codedecode.repository;

import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.SourceFileContent;
import org.springframework.data.jpa.repository.JpaRepository;

public interface SourceFileContentRepository extends JpaRepository<SourceFileContent, UUID> {

	Optional<SourceFileContent> findBySourceFileIdAndRepositoryId(UUID sourceFileId, UUID repositoryId);
}
