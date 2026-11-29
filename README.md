# RecallShift

RecallShift is a private study workspace that turns notes, public web pages, and text-based PDFs into practice questions backed by the original passages. Review them on a spaced-repetition schedule, connect related concepts, and practice applying them to new scenarios.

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

Open [localhost:3000](http://localhost:3000), create an account, and save your recovery code. Choose **Add knowledge** to save a note, approve a question, and start a session from **Revision plan**.

Run `docker compose down` to stop the app. Data persists in a Docker volume. If port 3000 is in use, set `RECALLSHIFT_PORT` in `.env` before starting.

## Documentation

- [Development setup, optional features, and tests](docs/development.md)
- [Standalone wireframe](design/technical_knowledge_wireframes.html)
- [Report a bug or request a feature](https://github.com/Yashasvishukla/RecallShift/issues)
