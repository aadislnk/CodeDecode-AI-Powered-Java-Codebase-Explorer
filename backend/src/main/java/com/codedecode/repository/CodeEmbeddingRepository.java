package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.CodeEmbedding;
import org.springframework.data.jpa.repository.JpaRepository;

public interface CodeEmbeddingRepository extends JpaRepository<CodeEmbedding, UUID> {

	Optional<CodeEmbedding> findByIdAndCodeChunk_SourceFile_Repository_Owner_Id(UUID id, UUID ownerId);

	List<CodeEmbedding> findByRepositoryIdAndEmbeddingModel(UUID repositoryId, String embeddingModel);

	List<CodeEmbedding> findByCodeChunkId(UUID codeChunkId);
}
