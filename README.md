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
2. Choose **Explore connections** to see topics supported by both readings. Select a node to see how the sources discuss the topic.
3. Open **Calendar** to see automatic review slots. Drag a reading to another time or open the event to edit its date and time.

To format briefs on Groq, set `GROQ_API_KEY` in `.env` and restart the API. The default `GROQ_MODEL` is `openai/gpt-oss-120b`. In **Settings**, enable **Format revision notes with Groq** and use **Check Groq connection** to check the key and model without sending saved text. [Groq API reference](https://console.groq.com/docs/api-reference.md)

Run `docker compose down` to stop the app. Data persists in a Docker volume. If port 3000 is in use, set `RECALLSHIFT_PORT` in `.env` before starting.

## Documentation

- [Ingestion, search, graph evidence and revision scheduling](docs/engineering-recall.md)
- [Development setup, optional features, and tests](docs/development.md)
- [Archived standalone wireframe](design/technical_knowledge_wireframes.html)
- [Report a bug or request a feature](https://github.com/Yashasvishukla/RecallShift/issues)
