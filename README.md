# MAMA+ FastAPI backend

## Run locally

From the repository root, install the dependencies and configure `.env` with a
private `JWT_SECRET_KEY`:

```bash
python -m pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

For Render, use the repository root as the service root. Set the build command
to `pip install -r requirements.txt && python -m database.migrate --apply` and
the start command to `uvicorn main:app --host 0.0.0.0 --port $PORT`. The
`.python-version` file pins the runtime to Python 3.13, which is supported by
the Turso SQLAlchemy driver.

Set `DB_URL` to the Turso `libsql://` database URL and `TURSO_TOKEN` to a
database auth token in the deployment environment. The migration command only
adds missing tables and known additive columns; it does not drop tables or
columns. Run `python -m database.migrate` without `--apply` to inspect the
pending changes first.
On Windows, the app uses local SQLite because Turso's SQLAlchemy driver is not
available there. It reads the workspace's `database/mama_plus.db`; the migration
command can still connect to Turso directly.

For the Cloudflare-hosted frontend, set `CORS_ORIGINS` in Railway to the
frontend's exact origin (for example,
`https://red-moon-c31f.angelkautsi09.workers.dev`). The frontend build uses
`VITE_API_BASE_URL` to call the Railway API directly; set it to the API's
origin without a trailing slash.

Password recovery email also requires these settings in `.env`:

```env
SMTP_HOST=smtp.example.org
SMTP_PORT=587
SMTP_USERNAME=your-smtp-user
SMTP_PASSWORD=your-smtp-password
SMTP_FROM_EMAIL=no-reply@example.org
FRONTEND_BASE_URL=http://localhost:3000
```

Use the SMTP credentials and frontend URL for the deployment environment.
Reset links expire after 30 minutes and can be used once.

The AI companion uses Gemini when a key is configured in `.env`:

```env
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-3.8-flash
GEMINI_FALLBACK_MODEL=gemini-3.6-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
```

The RAG pipeline extracts text from each PDF, PowerPoint, Markdown, or plain-text
document in `knowledge-base`, splits it into overlapping chunks, and
embeds chunks using Gemini's `gemini-embedding-001` model. Vectors and source
metadata are persisted in the local `.rag-index.sqlite3` SQLite index.
The chat endpoint embeds each question, retrieves the closest passages by cosine
similarity, and provides them to Gemini with the source filename and page or
slide for citations. It also provides the mother's profile and all recent
conversation messages included in the request. Gemini calls use at most one
short-delay retry for rate limits and temporary overloads. Unusable responses
fall back from `GEMINI_MODEL` to `GEMINI_FALLBACK_MODEL`; the default fallback
is `gemini-3.6-flash`. Both models use low thinking effort for faster responses.
Plain-text or fenced-JSON model replies are normalized;
if a provider call fails or no key is configured, the endpoint answers from the
existing index using local text retrieval without waiting for Gemini. After a
Gemini API error, chat stays in local mode for five minutes instead of repeating
requests to an unavailable provider. The local fallback includes concise,
source-linked guidance for common pregnancy questions (including fetal
movements, week-23 changes, pelvic discomfort, iron, and labour signs), then
uses a guide passage only when it clearly matches the question. If neither
provides a reliable answer, the mother is directed to her nurse or midwife
rather than given invented medical guidance. The local fallback does not
require embeddings or build the index.
Replies are brief by default and expand when a mother requests more detail.
Casual conversation is supported without forcing medical advice. The API returns
selected source citations separately from reply text so clients can display them
outside the chat bubble. Chat requests do not build or update the index. Run the
index command after adding or changing knowledge-base files.

Build the initial index after setting `GEMINI_API_KEY`:

```bash
python -m ai.knowledge_base
```

Only new or changed documents are embedded. Changing the embedding model
automatically refreshes the full index. To rebuild every document:

```bash
python -m ai.knowledge_base --rebuild
```

Document embedding requests are rate-limited for the Gemini free-tier quota,
and each completed source is committed separately so an interrupted indexing
run can resume without re-embedding completed files.

Run the frontend in a second terminal. Its `/api` requests are forwarded to
FastAPI.

On a new database, create the first administrator from the project root:

```bash
python -m bootstrap_admin
```

The command prompts for credentials and refuses to create another bootstrap
administrator once one exists.

## API areas

- `/users`: patient registration, login, account profile, and deactivation.
- `/patients`, `/nurses`, `/facilities`: clinical roster, assignments, and facility directory.
- `/symptoms`, `/appointments`, `/medications`: patient records and nurse review/scheduling.
- `/messages`, `/alerts`, `/emergency-alerts`: secure care-team communication and triage alerts.
- `/notifications`: mother-specific appointment and medication reminders, nurse replies, and read status.
- `/kick-sessions`, `/contractions`: maternal tracking records.
- `/articles`: admin-managed educational content.
- `/admin/users`: administrator user creation, listing, and account status updates.
- `/admin/knowledge-rules`, `/ai-audits`, `/admin/ai-audits`: clinical knowledge directives and auditable AI interactions.
- `/chat`: Gemini chat grounded in the local maternal knowledge base.
- `/system/activity`, `/admin/activity`, `/admin/reports`: operational activity history and administrator reports.

Clinical records require a bearer access token. Patients can access their own
records; nurses can access patients assigned to their nurse profile; admins
can manage system records. The migration creates new SQLAlchemy tables and
adds compatible columns required by existing patient, medication, notification,
appointment, and report tables.

Mothers cannot create or mark appointments complete. Nurses schedule visits
and must add follow-up instructions to complete one. An overdue scheduled visit
is marked missed the next time appointments or notifications are loaded.
Mother notification polling creates appointment reminders within 24 hours and
medication reminders around their scheduled dose time.

Medication regimens are assigned and edited by nurses or admins. Patients can
view only their own active medications and update their dose-adherence records.

The first administrator creates the default MAMA+ facility during initial
sign-in if the database has no facilities. The app's predefined educational
articles and AI knowledge rules are also seeded when their backend collections
are empty.
