
import os
import httpx
import json
import logging

logger = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"


def analyze_code_file(file_path: str):

    if not os.path.isfile(file_path):
        return {"status": "FAILED", "error": "File not found"}

    allowed_extensions = (".java", ".py", ".js", ".ts")

    if not file_path.endswith(allowed_extensions):
        return {"status": "FAILED", "error": "Unsupported file type"}

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            source_code = file.read(12000)

        prompt = f"""
You are DevPilot AI, a senior software engineer.

Analyze this source code.

File: {os.path.basename(file_path)}

Source code:
{source_code}

Return ONLY valid JSON with:
{{
    "file_name": "string",
    "purpose": "string",
    "code_quality": "GOOD or NEEDS_IMPROVEMENT",
    "potential_issues": ["issue 1"],
    "suggestions": ["suggestion 1"],
    "status": "ANALYZED"
}}
"""

        response = httpx.post(
            OLLAMA_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "format": "json"
            },
            timeout=180.0
        )

        response.raise_for_status()

        result = response.json()
        analysis = json.loads(result["response"])

        return analysis

    except Exception:
        logger.exception("Code analysis failed")
        return {
            "file_name": os.path.basename(file_path),
            "status": "FAILED",
            "error": "Code analysis failed. Please try again."
        }
