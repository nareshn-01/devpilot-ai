package com.devpilot.api.service;

import com.devpilot.api.dto.AiAnalysisResponse;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;

@Service
public class AiServiceClient {

    private final WebClient webClient;

    public AiServiceClient() {
        this.webClient = WebClient.builder()
                .baseUrl("http://localhost:8000")
                .build();
    }

    public String checkAiServiceHealth() {
        return webClient.get()
                .uri("/health")
                .retrieve()
                .bodyToMono(String.class)
                .block();
    }

    public AiAnalysisResponse analyzeTask(String title, String description) {

        return webClient.post()
                .uri("/api/v1/analyze")
                .bodyValue(new TaskAnalysisRequest(title, description))
                .retrieve()
                .bodyToMono(AiAnalysisResponse.class)
                .block();
    }

    private record TaskAnalysisRequest(
            String title,
            String description
    ) {}
}