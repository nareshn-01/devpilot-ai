
package com.devpilot.api.service;

import com.devpilot.api.repository.Repository;
import com.devpilot.api.repository.RepositoryRepository;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.UUID;

@Service
public class RepositoryService {

    private final RepositoryRepository repositoryRepository;

    public RepositoryService(RepositoryRepository repositoryRepository) {
        this.repositoryRepository = repositoryRepository;
    }

    public Repository createRepository(Repository repository) {
        if (repositoryRepository.existsByGithubUrl(repository.getGithubUrl())) {
            throw new IllegalArgumentException("Repository already exists");
        }

        return repositoryRepository.save(repository);
    }

    public List<Repository> getAllRepositories() {
        return repositoryRepository.findAll();
    }

    public Repository getRepositoryById(UUID id) {
        return repositoryRepository.findById(id)
                .orElseThrow(() ->
                        new IllegalArgumentException("Repository not found"));
    }
}
