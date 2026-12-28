package com.devpilot.api.controller;

import com.devpilot.api.dto.AiAnalysisResponse;
import com.devpilot.api.service.AiServiceClient;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/v1/ai")
public class AiServiceController {

    private final AiServiceClient aiServiceClient;

    public AiServiceController(AiServiceClient aiServiceClient) {
        this.aiServiceClient = aiServiceClient;
    }

    @GetMapping("/health")
    public String checkAiHealth() {
        return aiServiceClient.checkAiServiceHealth();
    }

    @PostMapping("/analyze")
    public AiAnalysisResponse analyzeTask(
            @RequestParam String title,
            @RequestParam String description) {

        return aiServiceClient.analyzeTask(title, description);
    }

    @GetMapping("/info")
    public Map<String, String> getAiInfo() {
        return Map.of(
                "service", "DevPilot AI",
                "version", "1.0.0",
                "status", "operational"
        );
    }
}
