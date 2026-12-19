package com.codedecode.service;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import com.codedecode.dto.conversation.ConversationDetailResponse;
import com.codedecode.dto.conversation.ConversationResponse;
import com.codedecode.dto.conversation.CreateConversationRequest;
import com.codedecode.dto.conversation.MessageResponse;
import com.codedecode.dto.conversation.SubmitQuestionRequest;
import com.codedecode.dto.conversation.SubmitQuestionResponse;
import com.codedecode.entity.CodeRepository;
import com.codedecode.entity.Conversation;
import com.codedecode.entity.IndexingJob;
import com.codedecode.entity.IndexingJobStatus;
import com.codedecode.entity.IndexingJobType;
import com.codedecode.entity.Message;
import com.codedecode.entity.MessageRole;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.integration.postgres.IndexingJobNotificationPublisher;
import com.codedecode.repository.ConversationRepository;
import com.codedecode.repository.IndexingJobRepository;
import com.codedecode.repository.MessageRepository;
import com.codedecode.repository.UserRepository;
import com.codedecode.security.CurrentUserService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

@Service
public class ConversationService {

	private final ConversationRepository conversationRepository;
	private final MessageRepository messageRepository;
	private final IndexingJobRepository indexingJobRepository;
	private final UserRepository userRepository;
	private final CurrentUserService currentUserService;
	private final ResourceOwnershipService resourceOwnershipService;
	private final IndexingJobNotificationPublisher indexingJobNotificationPublisher;

	public ConversationService(
			ConversationRepository conversationRepository,
			MessageRepository messageRepository,
			IndexingJobRepository indexingJobRepository,
			UserRepository userRepository,
			CurrentUserService currentUserService,
			ResourceOwnershipService resourceOwnershipService,
			IndexingJobNotificationPublisher indexingJobNotificationPublisher) {
		this.conversationRepository = conversationRepository;
		this.messageRepository = messageRepository;
		this.indexingJobRepository = indexingJobRepository;
		this.userRepository = userRepository;
		this.currentUserService = currentUserService;
		this.resourceOwnershipService = resourceOwnershipService;
		this.indexingJobNotificationPublisher = indexingJobNotificationPublisher;
	}

	@Transactional
	public ConversationResponse createConversation(UUID repositoryId, CreateConversationRequest request) {
		CodeRepository repository = resourceOwnershipService.requireOwnedRepository(repositoryId);
		UUID ownerId = currentUserService.getCurrentUserId();
		String title = request != null && StringUtils.hasText(request.title())
				? request.title().trim()
				: null;

		Conversation conversation = new Conversation(
				userRepository.getReferenceById(ownerId),
				repository.getId(),
				title);
		return ConversationResponse.from(conversationRepository.saveAndFlush(conversation));
	}

	@Transactional(readOnly = true)
	public List<ConversationResponse> listConversations(UUID repositoryId) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);
		UUID ownerId = currentUserService.getCurrentUserId();
		return conversationRepository
				.findByOwner_IdAndRepositoryIdOrderByUpdatedAtDesc(ownerId, repositoryId)
				.stream()
				.map(ConversationResponse::from)
				.toList();
	}

	@Transactional(readOnly = true)
	public ConversationDetailResponse getConversation(UUID conversationId) {
		Conversation conversation = resourceOwnershipService.requireOwnedConversation(conversationId);
		resourceOwnershipService.requireOwnedRepository(conversation.getRepositoryId());

		List<MessageResponse> messages = messageRepository
				.findByConversation_IdOrderByMessageIndexAsc(conversation.getId())
				.stream()
				.map(MessageResponse::from)
				.toList();

		return ConversationDetailResponse.from(conversation, messages);
	}

	@Transactional
	public SubmitQuestionResponse submitQuestion(UUID conversationId, SubmitQuestionRequest request) {
		UUID ownerId = currentUserService.getCurrentUserId();
		Conversation conversation = conversationRepository
				.findByIdAndOwnerIdForUpdate(conversationId, ownerId)
				.orElseThrow(() -> new ResourceNotFoundException("Conversation not found."));
		CodeRepository repository = resourceOwnershipService.requireOwnedRepository(conversation.getRepositoryId());

		int nextIndex = messageRepository
				.findMaxMessageIndexByConversationId(conversation.getId())
				.map(max -> max + 1)
				.orElse(0);

		String trimmedQuestion = request.question().trim();
		Message savedMessage = messageRepository.saveAndFlush(
				new Message(conversation, nextIndex, MessageRole.USER, trimmedQuestion));

		conversation.setUpdatedAt(Instant.now());
		conversationRepository.saveAndFlush(conversation);

		IndexingJob job = new IndexingJob(repository, IndexingJobType.QUESTION_ANSWER);
		job.setStatus(IndexingJobStatus.QUEUED);
		Map<String, Object> payload = new LinkedHashMap<>();
		payload.put("conversation_id", conversation.getId().toString());
		payload.put("user_message_id", savedMessage.getId().toString());
		payload.put("question", trimmedQuestion);
		job.setPayload(payload);

		IndexingJob savedJob = indexingJobRepository.saveAndFlush(job);
		indexingJobNotificationPublisher.notifyJobAvailable();

		return new SubmitQuestionResponse(
				conversation.getId(),
				MessageResponse.from(savedMessage),
				savedJob.getId(),
				savedJob.getStatus());
	}
}
