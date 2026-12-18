package com.codedecode.service;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import com.codedecode.dto.source.ClassSourceResponse;
import com.codedecode.dto.source.FileSourceResponse;
import com.codedecode.entity.CodeClass;
import com.codedecode.entity.SourceFile;
import com.codedecode.entity.SourceFileContent;
import com.codedecode.exception.InvalidLineRangeException;
import com.codedecode.exception.ResourceNotFoundException;
import com.codedecode.exception.SourceContentUnavailableException;
import com.codedecode.repository.CodeClassRepository;
import com.codedecode.repository.SourceFileContentRepository;
import com.codedecode.repository.SourceFileRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly = true)
public class SourceCodeRetrievalService {

	private final ResourceOwnershipService resourceOwnershipService;
	private final SourceFileRepository sourceFileRepository;
	private final SourceFileContentRepository sourceFileContentRepository;
	private final CodeClassRepository codeClassRepository;

	public SourceCodeRetrievalService(
			ResourceOwnershipService resourceOwnershipService,
			SourceFileRepository sourceFileRepository,
			SourceFileContentRepository sourceFileContentRepository,
			CodeClassRepository codeClassRepository) {
		this.resourceOwnershipService = resourceOwnershipService;
		this.sourceFileRepository = sourceFileRepository;
		this.sourceFileContentRepository = sourceFileContentRepository;
		this.codeClassRepository = codeClassRepository;
	}

	public FileSourceResponse getFileSource(
			UUID repositoryId,
			UUID fileId,
			Integer startLine,
			Integer endLine) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);
		validateLineRange(startLine, endLine);

		SourceFile sourceFile = sourceFileRepository
				.findByIdAndRepositoryIdWithPackage(fileId, repositoryId)
				.orElseThrow(() -> new ResourceNotFoundException("Source file not found."));

		String fullContent = loadRetainedSourceContent(sourceFile, repositoryId);
		SlicedSource sliced = sliceLines(fullContent, startLine, endLine);

		return new FileSourceResponse(
				repositoryId,
				sourceFile.getId(),
				sourceFile.getPath(),
				sourceFile.getRevision(),
				sourceFile.getLanguage(),
				sliced.startLine(),
				sliced.endLine(),
				sliced.totalLines(),
				sliced.content());
	}

	public ClassSourceResponse getClassSource(UUID repositoryId, UUID classId) {
		resourceOwnershipService.requireOwnedRepository(repositoryId);

		CodeClass codeClass = codeClassRepository
				.findByIdAndRepositoryIdWithSourceFile(classId, repositoryId)
				.orElseThrow(() -> new ResourceNotFoundException("Class not found."));

		SourceFile sourceFile = codeClass.getSourceFile();
		Integer startLine = codeClass.getStartLine();
		Integer endLine = codeClass.getEndLine();
		validateLineRange(startLine, endLine);

		String fullContent = loadRetainedSourceContent(sourceFile, repositoryId);
		SlicedSource sliced = sliceLines(fullContent, startLine, endLine);

		return new ClassSourceResponse(
				repositoryId,
				codeClass.getId(),
				codeClass.getQualifiedName(),
				codeClass.getSimpleName(),
				codeClass.getKind(),
				sourceFile.getId(),
				sourceFile.getPath(),
				sourceFile.getRevision(),
				sourceFile.getLanguage(),
				sliced.startLine(),
				sliced.endLine(),
				sliced.totalLines(),
				sliced.content());
	}

	private String loadRetainedSourceContent(SourceFile sourceFile, UUID repositoryId) {
		return sourceFileContentRepository
				.findBySourceFileIdAndRepositoryId(sourceFile.getId(), repositoryId)
				.map(SourceFileContent::getContent)
				.orElseThrow(() -> new SourceContentUnavailableException(
						"Source content is not available for file '" + sourceFile.getPath() + "'."));
	}

	static void validateLineRange(Integer startLine, Integer endLine) {
		if (startLine != null && startLine < 1) {
			throw new InvalidLineRangeException("startLine must be greater than or equal to 1.");
		}
		if (endLine != null && endLine < 1) {
			throw new InvalidLineRangeException("endLine must be greater than or equal to 1.");
		}
		if (startLine != null && endLine != null && endLine < startLine) {
			throw new InvalidLineRangeException("endLine must be greater than or equal to startLine.");
		}
	}

	static SlicedSource sliceLines(String content, Integer startLine, Integer endLine) {
		List<LineSpan> spans = computeLineSpans(content);
		int totalLines = spans.size();
		if (totalLines == 0) {
			if (startLine != null && startLine > 1) {
				throw new InvalidLineRangeException(
						"startLine (" + startLine + ") exceeds total line count (0).");
			}
			return new SlicedSource(1, 0, 0, "");
		}

		int effectiveStart = startLine != null ? startLine : 1;
		int effectiveEnd = endLine != null ? Math.min(endLine, totalLines) : totalLines;
		if (effectiveStart > totalLines) {
			throw new InvalidLineRangeException(
					"startLine (" + effectiveStart + ") exceeds total line count (" + totalLines + ").");
		}
		if (effectiveEnd < effectiveStart) {
			throw new InvalidLineRangeException("endLine must be greater than or equal to startLine.");
		}

		if (startLine == null && endLine == null) {
			return new SlicedSource(1, totalLines, totalLines, content);
		}

		int startOffset = spans.get(effectiveStart - 1).startOffset();
		int endOffset = spans.get(effectiveEnd - 1).endOffsetWithoutNewline();
		return new SlicedSource(
				effectiveStart,
				effectiveEnd,
				totalLines,
				content.substring(startOffset, endOffset));
	}

	private static List<LineSpan> computeLineSpans(String content) {
		List<LineSpan> spans = new ArrayList<>();
		int length = content.length();
		if (length == 0) {
			return spans;
		}

		int lineStart = 0;
		for (int i = 0; i < length; i++) {
			char ch = content.charAt(i);
			if (ch == '\r' || ch == '\n') {
				spans.add(new LineSpan(lineStart, i));
				if (ch == '\r' && i + 1 < length && content.charAt(i + 1) == '\n') {
					i++;
				}
				lineStart = i + 1;
			}
		}
		if (lineStart < length) {
			spans.add(new LineSpan(lineStart, length));
		}
		return spans;
	}

	private record LineSpan(int startOffset, int endOffsetWithoutNewline) {
	}

	record SlicedSource(int startLine, int endLine, int totalLines, String content) {
	}
}
