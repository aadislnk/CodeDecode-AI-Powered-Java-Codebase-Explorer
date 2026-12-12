package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.Conversation;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ConversationRepository extends JpaRepository<Conversation, UUID> {

	List<Conversation> findByOwner_IdAndRepositoryIdOrderByUpdatedAtDesc(UUID ownerId, UUID repositoryId);

	Optional<Conversation> findByIdAndOwner_Id(UUID id, UUID ownerId);

	@Lock(LockModeType.PESSIMISTIC_WRITE)
	@Query("""
			SELECT c
			FROM Conversation c
			WHERE c.id = :conversationId
			  AND c.owner.id = :ownerId
			""")
	Optional<Conversation> findByIdAndOwnerIdForUpdate(
			@Param("conversationId") UUID conversationId,
			@Param("ownerId") UUID ownerId);
}
