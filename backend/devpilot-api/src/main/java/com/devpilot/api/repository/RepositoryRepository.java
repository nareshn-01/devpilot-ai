
package com.devpilot.api.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import java.util.UUID;

public interface RepositoryRepository extends JpaRepository<Repository, UUID> {

    boolean existsByGithubUrl(String githubUrl);
}
