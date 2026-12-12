
ALTER TABLE users
ADD COLUMN password_hash TEXT;

ALTER TABLE users
ADD CONSTRAINT ck_users_password_hash_not_blank
CHECK (password_hash IS NULL OR btrim(password_hash) <> '');
