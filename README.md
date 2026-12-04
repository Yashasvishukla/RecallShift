# RecallShift

RecallShift turns notes, public web pages, and text-based PDFs into source-backed practice questions. It automatically schedules short revision sessions based on what you can recall. Its knowledge graph finds related material and gives you practice explaining how the same technology works across different scenarios.

## Quick start

Install Docker with Compose v2, then clone the repository and create your local configuration.

```sh
git clone https://github.com/Yashasvishukla/RecallShift.git
cd RecallShift
cp .env.example .env
```

Set distinct values for the three database passwords in `.env`, then start the app.

```sh
docker compose up -d --build
```

The default stack includes local semantic search. The first start downloads about 1.2 GB of model weights.

Open [localhost:3000](http://localhost:3000), create an account, and save your recovery code. Choose **Add knowledge** to save a reading. The capture form can schedule its technology explanations immediately. Open **Knowledge graph** to compare sources, or **Revision plan** to practice.

Run `docker compose down` to stop the app. Data persists in a Docker volume. If port 3000 is in use, set `RECALLSHIFT_PORT` in `.env` before starting.

## Documentation

- [Engineering ingestion, search, graph evidence and the 95% recall target](docs/engineering-recall.md)
- [Development setup, optional features, and tests](docs/development.md)
- [Standalone wireframe](design/technical_knowledge_wireframes.html)
- [Report a bug or request a feature](https://github.com/Yashasvishukla/RecallShift/issues)
