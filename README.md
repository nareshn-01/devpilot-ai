# DevPilot AI

**An Autonomous AI Software Engineering Agent**

DevPilot AI automates software engineering workflows using specialized AI agents for repository analysis, task analysis, code understanding, code modification, Git operations, requirement verification, and validation.

## Architecture

- **AI Service:** Python, FastAPI, specialized AI agents.
- **Backend:** Java 21, Spring Boot, REST APIs.
- **Database:** PostgreSQL 17 with Flyway migrations.
- **Infrastructure:** Docker Compose with PostgreSQL and Redis 7.

## Project Structure

- `ai-service/` – AI service and agent modules.
- `backend/devpilot-api/` – Spring Boot backend.
- `infrastructure/` – Docker Compose and environment template.
- `docs/` – Project documentation.
- `frontend/` – Frontend workspace.

## Setup

1. Install Java 21, Python 3.10+, Docker Desktop, and Git.
2. Go to `infrastructure/` and copy `.env.example` to `.env`.
3. Set a secure `POSTGRES_PASSWORD` in `infrastructure/.env`.
4. Start the database services with `docker compose up -d` from `infrastructure/`.
5. Set the backend environment variable `DB_PASSWORD` to the same password.
6. Start the backend from `backend/devpilot-api/` using `.\\mvnw.cmd spring-boot:run`.
7. Install AI dependencies from `ai-service/` using `pip install -r requirements.txt`.
8. Start the AI service using `uvicorn app.main:app --reload --port 8000`.

## Endpoints

- Backend: http://localhost:8080
- Backend health: http://localhost:8080/actuator/health
- AI service API docs: http://localhost:8000/docs

## Security

Never commit real passwords, API keys, or local `.env` files. Use the example environment file as a template.

## Status

This project is under active development.
