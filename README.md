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

1. Choose **Add source**, add text, an article URL or a text-based PDF and select **Create digest**. The digest opens directly. Choose **Start Active Recall** later, when you are ready to practise. Expand additional details and exceptions for a deeper review.
2. When two readings give different uses or settings for the same technology, the notes show one pair automatically. Open either citation to highlight the exact text. Try the [two sample readings](docs/revision-comparison.md#try-a-pair). The bell opens the hourly **Comparison inbox**. **Compare** lets you choose either design, swap them, inspect cited details and practise the pair. **Group comparison** supports up to 15 readings.
3. Open **Calendar** to see automatic review slots. Drag a reading to another time or open the event to edit its date and time.

## Optional AI features

To use [Muse Ember 1.1 (free)](https://openrouter.ai/meta/muse-ember-1.1:free) for revision briefs, comparisons, examples and practice suggestions, create an [OpenRouter key](https://openrouter.ai/settings/keys). Set these entries in the ignored local `.env` file.

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=
OPENROUTER_MODEL=meta/muse-ember-1.1:free
```

Fill in the key locally. After upgrading the code, run `docker compose up -d --build api worker hourly web` to apply pending migrations and update the services. In **Settings**, choose **Check OpenRouter connection**, enable **Format revision notes with OpenRouter** and save.

To switch models later, change only `OPENROUTER_MODEL` to another named `:free` model with JSON Schema support and run `docker compose up -d api worker`. RecallShift does not fall back to a paid model. See [provider configuration](docs/development.md#switch-generation-models) for limits and other providers.

Run `docker compose down` to stop the app. Data persists in a Docker volume. If port 3000 is in use, set `RECALLSHIFT_PORT` in `.env` before starting.

## Deploy on Vercel

For the monorepo deployment, see [Vercel deployment instructions](docs/vercel-deployment.md). The web service runs on Vercel; API, database and background workers run on a backend host.

## Documentation

- [Two-design comparison and evaluation](docs/RecallShift_Graph_Audit.md)

- [Research behind Active Recall and the comparison inbox](docs/active-recall.md)
- [How revision and comparisons select evidence, with a worked example](docs/revision-comparison.md)
- [Ingestion, search, graph evidence and revision scheduling](docs/engineering-recall.md)
- [Development setup, optional features, and tests](docs/development.md)
- [Archived standalone wireframe](design/technical_knowledge_wireframes.html)
- [Report a bug or request a feature](https://github.com/Yashasvishukla/RecallShift/issues)
