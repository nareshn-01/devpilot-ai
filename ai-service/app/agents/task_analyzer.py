
import json
import httpx
import logging

logger = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"



def analyze_task(title: str, description: str):

    prompt = f"""
You are DevPilot AI, an autonomous software engineering assistant.

Analyze the following software development task.

Title: {title}
Description: {description}

Return ONLY a valid JSON object with these fields:
{{
    "task_title": "string",
    "category": "BACKEND or FRONTEND or DATABASE or AUTHENTICATION or GENERAL",
    "implementation_steps": ["step 1", "step 2"],
    "likely_files": ["file1", "file2"],
    "status": "ANALYZED"
}}

Provide practical implementation steps and realistic file paths.
Do not include Markdown or explanations outside JSON.
"""

    try:
        response = httpx.post(
            OLLAMA_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {
                    "temperature": 0.2
                }
            },
            timeout=180.0
        )

        response.raise_for_status()

        result = response.json()

        ai_result = json.loads(result["response"])

        required_fields = [
            "task_title",
            "category",
            "implementation_steps",
            "likely_files",
            "status"
        ]

        for field in required_fields:
            if field not in ai_result:
                raise ValueError(f"Missing field: {field}")

        return ai_result

    except (httpx.HTTPError, json.JSONDecodeError, KeyError, ValueError):
        logger.exception("Task analysis failed")

        return {
            "task_title": title,
            "category": "GENERAL",
            "implementation_steps": [],
            "likely_files": [],
            "status": "FAILED",
            "error": "Task analysis failed. Please try again."
        }
