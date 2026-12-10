CREATE TABLE source_files (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    revision text NOT NULL,
    path text NOT NULL,
    content_hash text,
    language text,
    size_bytes bigint,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_source_files_repository
        FOREIGN KEY (repository_id) REFERENCES repositories (id) ON DELETE CASCADE,
    CONSTRAINT uq_source_files_repository_revision_path
        UNIQUE (repository_id, revision, path),
    CONSTRAINT uq_source_files_id_repository UNIQUE (id, repository_id),
    CONSTRAINT ck_source_files_revision_not_blank CHECK (btrim(revision) <> ''),
    CONSTRAINT ck_source_files_path_not_blank CHECK (btrim(path) <> ''),
    CONSTRAINT ck_source_files_size_nonnegative CHECK (size_bytes IS NULL OR size_bytes >= 0)
);

CREATE INDEX idx_source_files_repository_revision
    ON source_files (repository_id, revision);

CREATE TABLE java_packages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    package_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_java_packages_repository
        FOREIGN KEY (repository_id) REFERENCES repositories (id) ON DELETE CASCADE,
    CONSTRAINT uq_java_packages_id_repository UNIQUE (id, repository_id),
    CONSTRAINT uq_java_packages_repository_name UNIQUE (repository_id, package_name)
);

ALTER TABLE source_files
    ADD COLUMN package_id uuid;

ALTER TABLE source_files
    ADD CONSTRAINT fk_source_files_package_repository
        FOREIGN KEY (package_id, repository_id)
        REFERENCES java_packages (id, repository_id)
        ON DELETE SET NULL (package_id);

CREATE INDEX idx_source_files_package_repository
    ON source_files (package_id, repository_id)
    WHERE package_id IS NOT NULL;

CREATE TABLE classes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    source_file_id uuid NOT NULL,
    qualified_name text NOT NULL,
    simple_name text NOT NULL,
    kind text NOT NULL,
    modifiers text[] NOT NULL DEFAULT ARRAY[]::text[],
    super_class_name text,
    start_line integer,
    end_line integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_classes_source_file_repository
        FOREIGN KEY (source_file_id, repository_id)
        REFERENCES source_files (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT uq_classes_source_file_qualified_name
        UNIQUE (source_file_id, qualified_name),
    CONSTRAINT uq_classes_id_repository UNIQUE (id, repository_id),
    CONSTRAINT ck_classes_kind
        CHECK (kind IN ('class', 'interface', 'enum', 'record', 'annotation')),
    CONSTRAINT ck_classes_names_not_blank
        CHECK (btrim(qualified_name) <> '' AND btrim(simple_name) <> ''),
    CONSTRAINT ck_classes_start_line CHECK (start_line IS NULL OR start_line > 0),
    CONSTRAINT ck_classes_end_line
        CHECK (end_line IS NULL OR (end_line > 0 AND (start_line IS NULL OR end_line >= start_line)))
);

CREATE INDEX idx_classes_repository_qualified_name
    ON classes (repository_id, qualified_name);

CREATE TABLE class_members (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    class_id uuid NOT NULL,
    member_kind text NOT NULL,
    name text NOT NULL,
    signature text NOT NULL,
    field_type text,
    return_type text,
    parameters jsonb NOT NULL DEFAULT '[]'::jsonb,
    modifiers text[] NOT NULL DEFAULT ARRAY[]::text[],
    start_line integer,
    end_line integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_class_members_class_repository
        FOREIGN KEY (class_id, repository_id)
        REFERENCES classes (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT uq_class_members_class_kind_signature
        UNIQUE (class_id, member_kind, signature),
    CONSTRAINT ck_class_members_kind
        CHECK (member_kind IN ('method', 'field', 'constructor')),
    CONSTRAINT ck_class_members_names_not_blank
        CHECK (btrim(name) <> '' AND btrim(signature) <> ''),
    CONSTRAINT ck_class_members_parameters_array
        CHECK (jsonb_typeof(parameters) = 'array'),
    CONSTRAINT ck_class_members_field_type
        CHECK (member_kind <> 'field' OR field_type IS NOT NULL),
    CONSTRAINT ck_class_members_start_line CHECK (start_line IS NULL OR start_line > 0),
    CONSTRAINT ck_class_members_end_line
        CHECK (end_line IS NULL OR (end_line > 0 AND (start_line IS NULL OR end_line >= start_line)))
);

CREATE INDEX idx_class_members_class_kind
    ON class_members (class_id, member_kind);

CREATE TABLE class_dependencies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    source_class_id uuid NOT NULL,
    target_class_id uuid,
    target_qualified_name text NOT NULL,
    dependency_kind text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_class_dependencies_source_repository
        FOREIGN KEY (source_class_id, repository_id)
        REFERENCES classes (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT fk_class_dependencies_target_repository
        FOREIGN KEY (target_class_id, repository_id)
        REFERENCES classes (id, repository_id)
        ON DELETE SET NULL (target_class_id),
    CONSTRAINT uq_class_dependencies_source_target_kind
        UNIQUE (source_class_id, target_qualified_name, dependency_kind),
    CONSTRAINT ck_class_dependencies_target_name
        CHECK (btrim(target_qualified_name) <> ''),
    CONSTRAINT ck_class_dependencies_kind
        CHECK (dependency_kind IN (
            'extends', 'implements', 'imports', 'calls', 'instantiates',
            'field_type', 'parameter_type', 'return_type', 'annotation', 'other'
        ))
);

CREATE INDEX idx_class_dependencies_source
    ON class_dependencies (source_class_id, dependency_kind);

CREATE INDEX idx_class_dependencies_target
    ON class_dependencies (target_class_id)
    WHERE target_class_id IS NOT NULL;

CREATE TABLE code_chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    source_file_id uuid NOT NULL,
    class_id uuid,
    chunk_index integer NOT NULL,
    content text NOT NULL,
    content_hash text,
    start_line integer,
    end_line integer,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_code_chunks_source_file_repository
        FOREIGN KEY (source_file_id, repository_id)
        REFERENCES source_files (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT fk_code_chunks_class_repository
        FOREIGN KEY (class_id, repository_id)
        REFERENCES classes (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT uq_code_chunks_source_file_index
        UNIQUE (source_file_id, chunk_index),
    CONSTRAINT uq_code_chunks_id_repository UNIQUE (id, repository_id),
    CONSTRAINT ck_code_chunks_index_nonnegative CHECK (chunk_index >= 0),
    CONSTRAINT ck_code_chunks_content_not_blank CHECK (btrim(content) <> ''),
    CONSTRAINT ck_code_chunks_metadata_object CHECK (jsonb_typeof(metadata) = 'object'),
    CONSTRAINT ck_code_chunks_start_line CHECK (start_line IS NULL OR start_line > 0),
    CONSTRAINT ck_code_chunks_end_line
        CHECK (end_line IS NULL OR (end_line > 0 AND (start_line IS NULL OR end_line >= start_line)))
);

CREATE INDEX idx_code_chunks_repository
    ON code_chunks (repository_id);

CREATE INDEX idx_code_chunks_class
    ON code_chunks (class_id)
    WHERE class_id IS NOT NULL;

CREATE TABLE code_embeddings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    repository_id uuid NOT NULL,
    code_chunk_id uuid NOT NULL,
    embedding_model text NOT NULL,
    embedding_dimension smallint NOT NULL,
    embedding vector NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_code_embeddings_chunk_repository
        FOREIGN KEY (code_chunk_id, repository_id)
        REFERENCES code_chunks (id, repository_id) ON DELETE CASCADE,
    CONSTRAINT uq_code_embeddings_chunk_model
        UNIQUE (code_chunk_id, embedding_model),
    CONSTRAINT ck_code_embeddings_model_not_blank CHECK (btrim(embedding_model) <> ''),
    CONSTRAINT ck_code_embeddings_dimension
        CHECK (embedding_dimension BETWEEN 1 AND 16000),
    CONSTRAINT ck_code_embeddings_vector_dimension
        CHECK (vector_dims(embedding) = embedding_dimension)
);

CREATE INDEX idx_code_embeddings_repository_model
    ON code_embeddings (repository_id, embedding_model);
