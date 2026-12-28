# Deploy RecallShift on Vercel

RecallShift has a Next.js frontend and a long-running Python backend, including PostgreSQL/pgvector, ingestion workers, an hourly comparison job and an optional embeddings runtime. The root `vercel.json` deploys the web service from `frontend/`. It intentionally does not move the existing long-running workloads into Vercel Functions.

## 1. Deploy the backend first

On a Linux host with Docker Compose and a public HTTPS domain, clone the same revision, copy `.env.example` to `.env`, and set distinct production database passwords and any optional generation credentials. Do not commit secrets.

```sh
docker compose -f compose.yaml -f compose.vercel.yaml up -d --build api worker hourly embeddings
```

The migration service and PostgreSQL dependency start automatically. The API is published only on the backend host's loopback interface, port 8147. Configure a TLS reverse proxy (e.g. Caddy or Nginx) on that host to forward your API hostname to `http://127.0.0.1:8147`. Restrict public database, model and worker access; keep the API's secure cookies enabled. Confirm the HTTPS API responds before deploying the web service; the example domain below is a placeholder.

If you use hosted PostgreSQL or a separate worker deployment instead, run the same migrations and provide the corresponding `DATABASE_URL` / `WORKER_DATABASE_URL` to your API and workers. They must target the same database.

## 2. Import the repository on Vercel

- Root Directory: repository root (`./`).
- The root `vercel.json` configures Vercel Services and selects the Next.js workspace automatically.
- If Services is unavailable for the project, set Root Directory to `frontend` and Framework Preset to Next.js instead.
- Install: `npm ci`; build: `npm run build`; leave the output directory at the framework default.
- Add the environment variable `RECALLSHIFT_API=https://api.your-domain.example` for Preview and Production. Use the real deployed backend URL, without a trailing `/api` unless that prefix is part of your backend URL.
- Do not expose backend keys or database credentials through `NEXT_PUBLIC_*`. The browser calls the same-origin `/api/*` route; Next.js forwards the request to the backend.

The Vercel build fails with an actionable error if its API URL is absent or unsafe rather than shipping a site that silently proxies to localhost. Local development and the original Docker stack still use their existing API defaults.

## 3. Validate before production

```sh
cd frontend
node --test tests/vercel-config.test.mjs
npm run check
npm run build
```

After deployment, create a test account, confirm that the session persists, capture a text source, wait for the digest, mark it reviewed, and check the revision queue, graph and calendar. Confirm worker and hourly logs are healthy. Test a realistic PDF and a long comparison; Vercel and the HTTPS reverse proxy have their own body-size and request-duration limits. The local Next.js proxy timeout is not a guarantee that a hosted request can run for that duration. Use separate preview databases/backends if preview deployments must not access production data.
