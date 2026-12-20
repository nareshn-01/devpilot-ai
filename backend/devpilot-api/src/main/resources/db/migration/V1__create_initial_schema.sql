CREATE TABLE repositories (
                              id UUID PRIMARY KEY,
                              name VARCHAR(255) NOT NULL,
                              github_url VARCHAR(500) NOT NULL UNIQUE,
                              default_branch VARCHAR(255) NOT NULL DEFAULT 'main',
                              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE software_tasks (
                                id UUID PRIMARY KEY,
                                repository_id UUID NOT NULL REFERENCES repositories(id),
                                title VARCHAR(255) NOT NULL,
                                description TEXT,
                                task_type VARCHAR(50) NOT NULL,
                                status VARCHAR(50) NOT NULL,
                                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_software_tasks_repository_id
    ON software_tasks(repository_id);

CREATE INDEX idx_software_tasks_status
    ON software_tasks(status);