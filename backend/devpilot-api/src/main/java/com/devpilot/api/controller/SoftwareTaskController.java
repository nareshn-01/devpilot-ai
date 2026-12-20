package com.devpilot.api.controller;

import com.devpilot.api.task.SoftwareTask;
import com.devpilot.api.service.SoftwareTaskService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/tasks")
@CrossOrigin(origins = "*")
public class SoftwareTaskController {

    private final SoftwareTaskService taskService;

    public SoftwareTaskController(SoftwareTaskService taskService) {
        this.taskService = taskService;
    }

    @PostMapping
    public SoftwareTask createTask(@RequestBody SoftwareTask task) {
        return taskService.createTask(task);
    }

    @GetMapping
    public List<SoftwareTask> getAllTasks() {
        return taskService.getAllTasks();
    }

    @GetMapping("/{id}")
    public SoftwareTask getTaskById(@PathVariable UUID id) {
        return taskService.getTaskById(id);
    }

    @GetMapping("/repository/{repositoryId}")
    public List<SoftwareTask> getTasksByRepository(
            @PathVariable UUID repositoryId) {
        return taskService.getTasksByRepository(repositoryId);
    }

    @GetMapping("/status/{status}")
    public List<SoftwareTask> getTasksByStatus(
            @PathVariable String status) {
        return taskService.getTasksByStatus(status);
    }
    @PatchMapping("/{id}/status")
    public SoftwareTask updateTaskStatus(
            @PathVariable UUID id,
            @RequestParam String status) {

        return taskService.updateTaskStatus(id, status);
    }
}