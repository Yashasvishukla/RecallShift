# RecallShift

RecallShift is a private study workspace that turns notes, web pages, and text-based PDFs into source-backed questions for spaced practice.

- Import and search your sources, then approve questions against the original passages.
- Practice recall with FSRS scheduling, a daily time budget, and saved sessions.
- Connect concepts from different sources, explore the knowledge graph, and practice applying comparisons to new scenarios.

## Quick start

With Docker and Compose v2 installed, clone the repository and copy the example configuration.

```sh
git clone https://github.com/Yashasvishukla/RecallShift.git
cd RecallShift
cp .env.example .env
```

Choose three distinct database passwords in `.env`, then start the services.

```sh
docker compose up -d --build
```

Open [localhost:3000](http://localhost:3000), create an account, and save your recovery code. Add a source, approve a question, and start a revision session. Use **Ctrl+K** or **⌘K** to open workspace search.

Run `docker compose down` to stop the services. The database persists in a named volume. Set `RECALLSHIFT_PORT` in `.env` if port 3000 is busy.

## Optional features

- **Semantic search.** Start with `docker compose -f compose.yaml -f compose.semantic.yaml up -d --build` before importing material you want indexed. The local Qwen model downloads about 1.2 GB on its first startup. Use the same Compose files when stopping the stack.
- **Grok suggestions.** Set `XAI_API_KEY` and `GROK_MODEL` in `.env` and rerun the startup command. Enable suggestions in **Settings** and opt in on each import.

## Development

RecallShift uses Next.js, FastAPI, PostgreSQL with pgvector, and a separate import worker. GitHub Actions runs the frontend build and backend integration tests.

[Development setup and tests](docs/development.md) · [Operations and configuration](docs/operations.md) · [Standalone wireframe](design/technical_knowledge_wireframes.html)
