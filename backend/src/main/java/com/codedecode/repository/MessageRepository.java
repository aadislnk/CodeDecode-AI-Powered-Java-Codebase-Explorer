package com.codedecode.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.Message;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface MessageRepository extends JpaRepository<Message, UUID> {

	Optional<Message> findByIdAndConversation_Owner_Id(UUID id, UUID ownerId);

	List<Message> findByConversation_IdOrderByMessageIndexAsc(UUID conversationId);

	@Query("""
			SELECT MAX(m.messageIndex)
			FROM Message m
			WHERE m.conversation.id = :conversationId
			""")
	Optional<Integer> findMaxMessageIndexByConversationId(@Param("conversationId") UUID conversationId);
}
