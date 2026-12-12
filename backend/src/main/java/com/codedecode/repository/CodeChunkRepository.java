package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.CodeChunk;
import org.springframework.data.jpa.repository.JpaRepository;

public interface CodeChunkRepository extends JpaRepository<CodeChunk, UUID> {

	Optional<CodeChunk> findByIdAndSourceFile_Repository_Owner_Id(UUID id, UUID ownerId);

	List<CodeChunk> findBySourceFileIdOrderByChunkIndexAsc(UUID sourceFileId);
}
