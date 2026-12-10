ALTER TABLE indexing_jobs
    DROP CONSTRAINT ck_indexing_jobs_type;

ALTER TABLE indexing_jobs
    ADD CONSTRAINT ck_indexing_jobs_type
        CHECK (job_type IN ('repository_index', 'question_answer', 'semantic_search'));

ALTER TABLE indexing_jobs
    ADD COLUMN result jsonb;

ALTER TABLE indexing_jobs
    ADD CONSTRAINT ck_indexing_jobs_result_object
        CHECK (result IS NULL OR jsonb_typeof(result) = 'object');
