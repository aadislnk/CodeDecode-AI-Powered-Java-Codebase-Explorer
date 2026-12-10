package com.codedecode.repository;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import com.codedecode.entity.IndexingJob;
import com.codedecode.entity.IndexingJobStatus;
import com.codedecode.entity.IndexingJobType;
import org.springframework.data.jpa.repository.JpaRepository;

public interface IndexingJobRepository extends JpaRepository<IndexingJob, UUID> {

	List<IndexingJob> findByRepository_IdOrderByCreatedAtDesc(UUID repositoryId);

	Optional<IndexingJob> findByIdAndRepository_Owner_Id(UUID id, UUID ownerId);

	boolean existsByRepository_IdAndJobTypeAndStatusIn(
			UUID repositoryId,
			IndexingJobType jobType,
			Collection<IndexingJobStatus> statuses);

	List<IndexingJob> findByStatusInAndAvailableAtLessThanEqualOrderByAvailableAtAscCreatedAtAsc(
			Collection<IndexingJobStatus> statuses,
			Instant availableAt);
}
