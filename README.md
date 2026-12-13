# RecallShift

RecallShift turns articles, pasted text, and PDFs into structured reading briefs. It connects related sources in an interactive graph and automatically schedules readings in a calendar you can reschedule.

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

Open [localhost:3000](http://localhost:3000), create an account, and save your recovery code.

1. Choose **Add source**, paste an article URL, and select **Create digest**. The digest presents a takeaway and short sections you can scan.
2. Choose **Explore connections** to compare choices documented in two readings. Select a source to see the differences side by side and open the passage behind each point.
3. Open **Calendar** to see automatic review slots. Drag a reading to another time or open the event to edit its date and time.

## Optional AI features

To use [Muse Ember 1.1 (free)](https://openrouter.ai/meta/muse-ember-1.1:free) for revision briefs, comparisons, examples and practice suggestions, create an [OpenRouter key](https://openrouter.ai/settings/keys). Set these entries in the ignored local `.env` file.

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=
OPENROUTER_MODEL=meta/muse-ember-1.1:free
```

Fill in the key locally. After upgrading the code, run `docker compose up -d --build api worker web` to apply pending migrations and update the services. In **Settings**, choose **Check OpenRouter connection**, enable **Format revision notes with OpenRouter** and save.

To switch models later, change only `OPENROUTER_MODEL` to another named `:free` model with JSON Schema support and run `docker compose up -d api worker`. RecallShift does not fall back to a paid model. See [provider configuration](docs/development.md#switch-generation-models) for limits and other providers.

Run `docker compose down` to stop the app. Data persists in a Docker volume. If port 3000 is in use, set `RECALLSHIFT_PORT` in `.env` before starting.

## Documentation

- [How revision and comparisons select evidence, with a worked example](docs/revision-comparison.md)
- [Ingestion, search, graph evidence and revision scheduling](docs/engineering-recall.md)
- [Development setup, optional features, and tests](docs/development.md)
- [Archived standalone wireframe](design/technical_knowledge_wireframes.html)
- [Report a bug or request a feature](https://github.com/Yashasvishukla/RecallShift/issues)
