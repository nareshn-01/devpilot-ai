package com.devpilot.api.task;

import org.springframework.data.jpa.repository.JpaRepository;
import java.util.List;
import java.util.UUID;

public interface SoftwareTaskRepository
        extends JpaRepository<SoftwareTask, UUID> {

    List<SoftwareTask> findByRepositoryId(UUID repositoryId);

    List<SoftwareTask> findByStatus(String status);
}