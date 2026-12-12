package com.codedecode.service;

import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.ClassDependency;
import com.codedecode.entity.ClassMember;
import com.codedecode.entity.CodeChunk;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.CodeEmbedding;
import com.codedecode.entity.CodeRepository;
import com.codedecode.entity.Conversation;
import com.codedecode.entity.IndexingJob;
import com.codedecode.entity.JavaPackage;
import com.codedecode.entity.Message;
import com.codedecode.entity.SourceFile;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.repository.ClassDependencyRepository;
import com.codedecode.repository.ClassMemberRepository;
import com.codedecode.repository.CodeChunkRepository;
import com.codedecode.repository.CodeClassRepository;
import com.codedecode.repository.CodeEmbeddingRepository;
import com.codedecode.repository.CodeRepositoryRepository;
import com.codedecode.repository.ConversationRepository;
import com.codedecode.repository.IndexingJobRepository;
import com.codedecode.repository.JavaPackageRepository;
import com.codedecode.repository.MessageRepository;
import com.codedecode.repository.SourceFileRepository;
import com.codedecode.security.CurrentUserService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly = true)
public class ResourceOwnershipService {

	private final CurrentUserService currentUserService;
	private final CodeRepositoryRepository codeRepositoryRepository;
	private final IndexingJobRepository indexingJobRepository;
	private final ConversationRepository conversationRepository;
	private final SourceFileRepository sourceFileRepository;
	private final JavaPackageRepository javaPackageRepository;
	private final CodeClassRepository codeClassRepository;
	private final ClassMemberRepository classMemberRepository;
	private final ClassDependencyRepository classDependencyRepository;
	private final CodeChunkRepository codeChunkRepository;
	private final CodeEmbeddingRepository codeEmbeddingRepository;
	private final MessageRepository messageRepository;

	public ResourceOwnershipService(
			CurrentUserService currentUserService,
			CodeRepositoryRepository codeRepositoryRepository,
			IndexingJobRepository indexingJobRepository,
			ConversationRepository conversationRepository,
			SourceFileRepository sourceFileRepository,
			JavaPackageRepository javaPackageRepository,
			CodeClassRepository codeClassRepository,
			ClassMemberRepository classMemberRepository,
			ClassDependencyRepository classDependencyRepository,
			CodeChunkRepository codeChunkRepository,
			CodeEmbeddingRepository codeEmbeddingRepository,
			MessageRepository messageRepository) {
		this.currentUserService = currentUserService;
		this.codeRepositoryRepository = codeRepositoryRepository;
		this.indexingJobRepository = indexingJobRepository;
		this.conversationRepository = conversationRepository;
		this.sourceFileRepository = sourceFileRepository;
		this.javaPackageRepository = javaPackageRepository;
		this.codeClassRepository = codeClassRepository;
		this.classMemberRepository = classMemberRepository;
		this.classDependencyRepository = classDependencyRepository;
		this.codeChunkRepository = codeChunkRepository;
		this.codeEmbeddingRepository = codeEmbeddingRepository;
		this.messageRepository = messageRepository;
	}

	public CodeRepository requireOwnedRepository(UUID repositoryId) {
		return requireOwned(
				codeRepositoryRepository.findByIdAndOwner_Id(repositoryId, currentUserService.getCurrentUserId()),
				"Repository");
	}

	public IndexingJob requireOwnedIndexingJob(UUID jobId) {
		return requireOwned(
				indexingJobRepository.findByIdAndRepository_Owner_Id(jobId, currentUserService.getCurrentUserId()),
				"Indexing job");
	}

	public Conversation requireOwnedConversation(UUID conversationId) {
		return requireOwned(
				conversationRepository.findByIdAndOwner_Id(conversationId, currentUserService.getCurrentUserId()),
				"Conversation");
	}

	public Message requireOwnedMessage(UUID messageId) {
		return requireOwned(
				messageRepository.findByIdAndConversation_Owner_Id(messageId, currentUserService.getCurrentUserId()),
				"Message");
	}

	public SourceFile requireOwnedSourceFile(UUID sourceFileId) {
		return requireOwned(
				sourceFileRepository.findByIdAndRepository_Owner_Id(
						sourceFileId,
						currentUserService.getCurrentUserId()),
				"Source file");
	}

	public JavaPackage requireOwnedJavaPackage(UUID packageId) {
		return requireOwned(
				javaPackageRepository.findByIdAndRepository_Owner_Id(
						packageId,
						currentUserService.getCurrentUserId()),
				"Java package");
	}

	public CodeClass requireOwnedClass(UUID classId) {
		return requireOwned(
				codeClassRepository.findByIdAndSourceFile_Repository_Owner_Id(
						classId,
						currentUserService.getCurrentUserId()),
				"Class");
	}

	public ClassMember requireOwnedClassMember(UUID memberId) {
		return requireOwned(
				classMemberRepository.findByIdAndCodeClass_SourceFile_Repository_Owner_Id(
						memberId,
						currentUserService.getCurrentUserId()),
				"Class member");
	}

	public ClassDependency requireOwnedClassDependency(UUID dependencyId) {
		return requireOwned(
				classDependencyRepository.findByIdAndSourceClass_SourceFile_Repository_Owner_Id(
						dependencyId,
						currentUserService.getCurrentUserId()),
				"Class dependency");
	}

	public CodeChunk requireOwnedCodeChunk(UUID chunkId) {
		return requireOwned(
				codeChunkRepository.findByIdAndSourceFile_Repository_Owner_Id(
						chunkId,
						currentUserService.getCurrentUserId()),
				"Code chunk");
	}

	public CodeEmbedding requireOwnedCodeEmbedding(UUID embeddingId) {
		return requireOwned(
				codeEmbeddingRepository.findByIdAndCodeChunk_SourceFile_Repository_Owner_Id(
						embeddingId,
						currentUserService.getCurrentUserId()),
				"Code embedding");
	}

	private static <T> T requireOwned(Optional<T> resource, String resourceName) {
		return resource.orElseThrow(() -> new ResourceNotFoundException(resourceName + " not found."));
	}
}
