package com.devpilot.api.service;

import com.devpilot.api.task.SoftwareTask;
import com.devpilot.api.task.SoftwareTaskRepository;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.UUID;

@Service
public class SoftwareTaskService {

    private final SoftwareTaskRepository taskRepository;

    public SoftwareTaskService(SoftwareTaskRepository taskRepository) {
        this.taskRepository = taskRepository;
    }

    public SoftwareTask createTask(SoftwareTask task) {
        task.setStatus("PENDING");
        return taskRepository.save(task);
    }

    public List<SoftwareTask> getAllTasks() {
        return taskRepository.findAll();
    }

    public SoftwareTask getTaskById(UUID id) {
        return taskRepository.findById(id)
                .orElseThrow(() ->
                        new IllegalArgumentException("Task not found"));
    }

    public List<SoftwareTask> getTasksByRepository(UUID repositoryId) {
        return taskRepository.findByRepositoryId(repositoryId);
    }

    public List<SoftwareTask> getTasksByStatus(String status) {
        return taskRepository.findByStatus(status);
    }
    public SoftwareTask updateTaskStatus(UUID id, String status) {

        SoftwareTask task = getTaskById(id);

        if (!List.of("PENDING", "IN_PROGRESS", "COMPLETED", "FAILED")
                .contains(status.toUpperCase())) {
            throw new IllegalArgumentException("Invalid task status");
        }

        task.setStatus(status.toUpperCase());

        return taskRepository.save(task);
    }
}