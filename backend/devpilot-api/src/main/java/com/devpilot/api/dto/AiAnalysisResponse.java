package com.devpilot.api.dto;

import java.util.List;

public record AiAnalysisResponse(
        String task_title,
        String category,
        List<String> implementation_steps,
        List<String> likely_files,
        String status
) {}