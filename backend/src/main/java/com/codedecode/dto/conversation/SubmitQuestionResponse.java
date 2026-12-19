package com.codedecode.dto.conversation;

import java.util.UUID;
import com.codedecode.entity.IndexingJobStatus;

public record SubmitQuestionResponse(
		UUID conversationId,
		MessageResponse message,
		UUID jobId,
		IndexingJobStatus jobStatus) {
}
