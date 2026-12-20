
package com.devpilot.api.controller;

import com.devpilot.api.repository.Repository;
import com.devpilot.api.service.RepositoryService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/repositories")
@CrossOrigin(origins = "*")
public class RepositoryController {

    private final RepositoryService repositoryService;

    public RepositoryController(RepositoryService repositoryService) {
        this.repositoryService = repositoryService;
    }

    @PostMapping
    public Repository createRepository(@RequestBody Repository repository) {
        return repositoryService.createRepository(repository);
    }

    @GetMapping
    public List<Repository> getAllRepositories() {
        return repositoryService.getAllRepositories();
    }

    @GetMapping("/{id}")
    public Repository getRepositoryById(@PathVariable UUID id) {
        return repositoryService.getRepositoryById(id);
    }
}
