# QAMind AI

QAMind reviews software before anyone writes code. It reads requirements and lists what is ambiguous, missing, untestable or risky. It checks designs for accessibility, consistency and missing states, and scores how ready they are to build. It writes test cases, runs browser and API tests, and keeps screenshots and videos of them. When tests fail, it looks for the cause, writes bug reports and checks whether they were reported before. For a code change, it chooses the tests to run, it compares pages with their design in Figma, measures how the application copes with many users, looks for security problems, and it says whether the product is ready to release. Every finding links to the words or the part of the screen it is about.

All five phases are built: accounts, projects, document upload, a searchable knowledge base, and the agents for requirement analysis, design QA, test cases, API tests, test runs, failure investigation, bug reports, duplicate detection, regression planning, visual comparison, performance testing, security testing and the sign-off of a release, plus a dashboard and access for build pipelines. See [What is not here yet](#what-is-not-here-yet).

## Run it

You need Docker with Compose.

```sh
cp .env.example .env
# put the output of `openssl rand -hex 32` after QAMIND_SECRET_KEY= in .env
docker compose up -d --build --wait
```

Open http://localhost:3000, create an account and a project, and upload the two files in `samples/`. Then open `instant-transfers` and choose **Analyze requirements**.

The first upload takes longer, because the worker downloads the embedding model (about 70 MB) from huggingface.co. If your server can't reach it, set `QAMIND_EMBEDDING_MODEL_PATH`.

To try a design review, open **Designs**, choose **Add pictures** and select everything in `samples/send-money-design/` except `design-tokens.json`. Add that one under **Design system**.

### Try a test run

The demo bank is a small application with four mistakes in it. Start it with `docker compose --profile demo up -d --wait`, then:

1. Under **Documents**, choose the type **API specification** and add `samples/transfers-api.yaml`.
2. Under **Runs**, set the application to `http://demo:9000` and the API to `http://demo:9000/api`. Add the variable `token` with the value `demo-token`.
3. Under **Tests**, choose **Generate tests**, then **Run**, and include the tests that change data.

Three of the 28 tests fail, and each is a real mistake in the demo: it accepts transfers above the limit, and it shows a transfer to people who aren't signed in, or whose token is wrong. The fourth mistake is in the web page, for a browser test to find: sign in as `ana@example.com` with `demo-password`, send money, and see that nothing mentions the fee.

On the page of the run, **Export report (HTML)** downloads the results as one file with the screenshots in it. It opens in any browser, also without QAMind, and can be printed or saved as a PDF.

Then choose **Investigate failures**. The three failed tests become two bug reports, because two of them have the same cause.

### Try the performance, security and sign-off agents

With the demo bank set up as above:

1. Under **Settings**, tick the box under **Load and security tests** and choose **Allow these tests**.
2. Under **Performance**, choose **Test the performance**. The demo is small and quick, so expect a good result.
3. Under **Security**, choose **Scan the security**. It finds the transfer that anyone can read without signing in.
4. Under **Sign-off**, choose **Judge a release**. The answer is NO-GO, with the reasons.

### Try the visual comparison

With the demo bank running and its address set as above:

1. Under **Designs**, choose **Add pictures** and select everything in `samples/northbank-design/`: a screen for desktop and one for phones.
2. Under **Visual**, choose **Compare a page** and give the page `/pay`.

It finds the seven differences that the demo's mistakes cause. The page `/pay?mistakes=none` is built as designed, and nothing is found on it.

### Update from an earlier phase

Copy the new files over the old ones, but keep your `.env`. If you changed ports in `compose.yaml`, keep that file too: the new container is in `compose.override.yaml`, which Docker Compose adds by itself. Then run `docker compose up -d --build --wait`. It updates the database and keeps your accounts, projects, documents and designs. If the test runner from phase 3 isn't there yet, the first build downloads about 300 MB for the test runner, most of it a browser.

The code of the interface is now in `frontend/src`. After copying over an older version, the folders `frontend/app`, `frontend/components` and `frontend/lib` are left behind. Docker ignores them. Delete them before you use `npm run dev`.

QAMind no longer runs an AI model on your own computer. If your version did, remove its container and the downloaded model, about 3.5 GB. This doesn't touch your data:

```sh
docker rm -f qamind-llm-1
docker volume rm qamind_llm
```

Delete `compose.gpu.yaml` too, if it is there. `QAMIND_LLM_PROVIDER=local` in an old `.env` now means the same as `none`: fixed rules, and nothing is sent to anyone.

### Turn on the AI model

Set one key in `.env`, then run `docker compose up -d` again.

| Provider | Key | Model |
| --- | --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` | `claude-opus-5-6` unless you set `QAMIND_LLM_MODEL` |
| OpenAI | `OPENAI_API_KEY` | set `QAMIND_LLM_MODEL` |
| Google | `GOOGLE_API_KEY` | `gemini-3.8-flash` unless you set `QAMIND_LLM_MODEL` |

Your documents and pictures of your designs are sent to the provider you choose. Claude Opus 5.6 requires 30-day data retention at Anthropic. If your organization has zero data retention, set `QAMIND_LLM_MODEL=claude-opus-5-5`.

For Claude, QAMind turns on server-side fallbacks: if a safety filter declines a document, which can happen with requirements about fraud or attacks, Anthropic tries another Claude model. To turn that off, remove `fallbacks` in `backend/app/llm.py`.

**Without a key**, or with `QAMIND_LLM_PROVIDER=none`, QAMind uses fixed rules. They catch vague words, missing acceptance criteria, open decisions and common omissions in English text. They don't understand the product, and the interface says so on every result.

## How it works

```
browser ── web (Next.js) ── api (FastAPI) ── PostgreSQL   accounts, projects, results, audit log
                                │    ├────── Redis        sign-in throttling
                                │    ├────── Qdrant       knowledge base vectors
                             RabbitMQ └───── S3 storage   original files
                                │
                                ├── worker (Dramatiq + LangGraph)   the agents that read and write
                                └── runner (Dramatiq + Playwright)  test runs, with a browser
```

An upload is stored, then the worker extracts its text, splits it into passages and indexes them. An analysis is a LangGraph graph with four steps:

1. **Read the document.** Extract requirements, business rules and actors.
2. **Look up related documents.** Search the rest of the project for passages on the same subjects.
3. **Review.** Find ambiguities, gaps, missing criteria and risks, with the related passages in view.
4. **Link findings to the text.** Look up every quote in the document. A quote that isn't there is flagged.

### Long documents

A document of more than 40,000 characters is split when it is uploaded, by `backend/app/splitting.py`. No model is involved. The page of the document lists the parts, and `GET /api/projects/{project}/documents/{document}/chunks?text=true` returns them as JSON.

1. **Find the structure.** Headings come from Markdown, Word styles, the bookmarks of a PDF or its large print, and from the wording: “Chapter 2”, “Part III”, “Section 4”, “1.”, “1.1”, capitals. Tables of contents and numbered lists are told apart from headings.
2. **Cut between sections.** Neighbouring sections stay together as long as they fit. One that is too long is cut at its subsections, then between paragraphs, then between sentences. Tables, lists, code and figures stay whole. One that is longer than a part by itself is cut between rows, items or lines.
3. **Describe each part.** It gets an id, the name and title of the document, its section and subsection, its length and its number, such as “3 of 12”. Its text starts with the titles it belongs under, and with the header of a table that it continues.

A part has at most 38,500 characters, including that description. Together the parts are exactly the text of the document, in order.

The requirement analysis and the test cases read a document in parts when it is longer than the model reads at once: 400,000 characters, or what `QAMIND_MAX_ANALYSIS_CHARS` says. Each part is read and reviewed with the titles of the requirements in the other parts in view, and the results are put together with one numbering. If the answer about a part gets too long, that part is split again. After an interruption, work continues with the part it was at.

Contradictions between two parts can be missed, because no request sees both in full. API descriptions are not read in parts: fixed rules read them whole.

### Design reviews

A design comes from a Figma link, or from pictures of the screens. For Figma, an owner adds a personal access token that can read file content. It is stored encrypted with `QAMIND_SECRET_KEY`, so after changing that key, add the token again. Editors can import any file the token can open, so use an account that sees only what they may see.

Figma limits how often files can be read, to as few as 20 requests a month for View and Collab seats. An import takes two or three requests, and reviews use the stored copy.

1. **Measure.** Contrast, target sizes, text sizes, colours, fonts, spacing and component use are calculated from the layers. No model is involved.
2. **Look up related requirements** in the knowledge base.
3. **Look at the screens.** The model sees the pictures, eight at a time, and reports what can't be calculated.
4. **Conclude.** Missing states and components, UI test cases and a checklist.
5. **Score.** Each category starts at 100 and loses 20 points for a high-severity problem, 7 for medium and 2 for low. The total weighs accessibility 35%, completeness 25%, consistency 20% and layout 20%. A design is ready from 85 points with no high-severity problem open.

Findings are marked as measured or as the model's judgement. With pictures only, everything is judgement, so an AI model is required. Without a model, a Figma design still gets its measurements, and missing states are guessed from names and words.

### Tests

**Test cases** come from a document or a design, in ten categories. They build on the analysis or review, if there is one. With a model, those that a browser can check also get browser steps. Without a model, they come from the wording of the document, or from the design review.

Without a model, a document gives three kinds of cases: what its sentences, lists and tables say, each limit, time and acceptance criterion with its opposite, and the common checks for each function, such as wrong input, a lost connection, someone else's data, a keyboard or a phone. The common checks are not in the document. Their description says so and a note counts them, so confirm what they expect and delete those that don't fit. Parts with headings such as "Out of scope" or "Background" are left out. One document gives at most 400 of these cases. Generating again adds only what is new.

Every test case has the same seven columns, on the page and in the spreadsheet export: Priority, Test Scenario, Descriptions, Preconditions, Test Steps, Expected Result and Actual Result. Actual Result stays empty until a tester opens the test and fills it in. In the export, test data is listed under the steps.

**Samples** decide how new test cases look. Paste one or more from a spreadsheet on the Tests page, or open a test and choose **Use as sample**, up to 10 in a project. `samples/sample-test-cases.csv` has two to try. With a model, the samples go along with every request, and new cases copy their wording, fields, naming, step size and results. Without a model, fixed rules copy what can be measured: the opening words and ids of scenarios, the pattern of descriptions, shared preconditions and first steps, "should" or not, lines and full stops. They can't work out screens, fields or buttons that the document doesn't name, so such a step is left in [brackets], and a note says when cases have fewer steps than the samples. In both modes a sample gives form, never facts. API tests and tests from a design review without a model keep their own wording.

**API tests** come from an OpenAPI 3, Swagger 2 or Postman file that was added as an **API specification**. Fixed rules write tests for status codes, the shape of answers, sign-in, limits, required fields, speed and rate limits. With a model, it adds tests that the description alone doesn't suggest.

A test is stored as data, never as code, so a document can't smuggle a program into the runner. Browser steps are lines such as `click button "Sign in"`, and an API test is one request with what to expect. Exports turn them into Playwright, Pytest, REST Assured, Postman or Karate files, or a spreadsheet. In those, `{{token}}` is read from the environment variable `QA_TOKEN`, or in Postman from the variable `token`.

**Runs** happen in the `runner` container. A test **fails** when the application does something else than expected, and is **blocked** when it could not be carried out, for example because the address doesn't answer. Tests that create, change or delete data run only when someone asks for that.

- `localhost` means the computer that Docker runs on. On Linux, the application must then listen on more than `127.0.0.1`.
- Values of variables are stored encrypted with `QAMIND_SECRET_KEY`, and are taken out of results before they are saved. They can still be visible in a screenshot or video, so use test accounts.
- Editors can send requests to any address that an owner sets, from inside your network. The runner refuses QAMind's own database and services.
- Screenshots and videos stay until the run is deleted.

### Failures and bugs

**Investigate failures** on the page of a run starts three agents, one after the other:

1. **Failure investigation.** Failures with the same visible cause are put together. For each group, the model reads the steps, request and answer, console, network calls, page content, timing, screenshot, results of earlier runs and related requirements. It says whether the application, the test or the environment is wrong, and gives the probable cause, how sure it is, and a suggested fix. Quotes that aren't in the record are removed, and a cause without any proof gets at most 50%.
2. **Bug reports.** Every defect becomes a draft with environment, steps, expected and actual result, logs, screenshot and video. When a test fails again for a bug that is known, the bug is counted instead of reported again. A fixed bug that comes back is reopened, and a failure that was marked as **Not a bug** stays quiet.
3. **Duplicates.** Vector search finds similar bugs and issues, and the model judges how probable it is that they are the same.

Without a model, fixed rules sort the failures by status codes, server errors and messages, and duplicates are judged by the words they share. Both are rougher.

An owner can connect one **issue tracker** per project: GitHub Issues, Jira Cloud or Azure DevOps. QAMind copies its latest 500 issues, again at every investigation. It creates an issue only when an editor sends a bug. Jira and Azure DevOps also get the screenshot and video. GitHub has no way to receive files, so add those by hand.

The record of a failure, with its screenshot, goes to the model provider you chose. Videos are attached to reports but not analyzed.

### Changes and regression tests

Under **Regression**, add a pull request, commit or comparison from GitHub, or the output of `git diff` from anywhere.

1. **Read the change.** Files, functions, addresses and packages. The contents of files such as `.env` or `*.pem` are not kept or sent anywhere.
2. **Look up related requirements.**
3. **Impact.** The model names what users could notice, the risks, the tests that matter and behaviour that no test covers. It sees the diff, not the rest of the repository.
4. **Choose and order.** Tests get the levels *must*, *should* and *can wait*. The most relevant run first, and quick ones before slow ones.

The risk score is a sum of reasons, and the page shows each with its points. Without a model, tests are chosen by the addresses and words they share with the change. In both cases, a test that failed when the same files changed before moves up.

To read a private repository, connect it as the issue tracker with a token that can also read Contents and Pull requests.

### Performance tests

Under **Performance**, QAMind sends the requests of your API tests, and pages if you name some, as many users at once would. Every kind starts with one user, to know how fast the application is when it is idle.

| Kind | What it does |
| --- | --- |
| Load | the number of users you expect |
| Scalability | more and more users, up to that number |
| Stress | up to four times that number, until the limits break, and then whether it recovers |
| Endurance | the same load for up to 30 minutes, to find leaks and slowing down |

The numbers are measured, and fixed rules find the bottlenecks: slow requests, a point from which more users bring no more answers, errors, slowing down over time, large answers without compression. If the application has a metrics address in the Prometheus format, processor, memory and connections are read too. A model, if there is one, only rewrites the advice.

One load test runs at a time. All of its traffic comes from the `worker` container on your computer, so a report says when that computer was the limit. The largest number of users is 500.

### Visual comparisons

A comparison opens a page of the running application at the size of each screen you choose, up to four, such as the desktop and the phone version. It reads every text, box and picture on it, finds the matching one in the design, and measures:

| What | Reported from |
| --- | --- |
| Missing, not in the design, other words | always |
| Position, gap, padding | more than 2 px |
| Width and height | more than 2 px and 2% |
| Text size, line height, weight, letter spacing | 0.5 px, 1 px, more than 50, 0.3 px |
| Font | the one the browser drew with, not only the one the style asks for |
| Colour, border, corners | a difference that people can see, 1 px |
| Sideways scrolling, and content that jumps while the page loads | always, more than 4 px |

A gap is measured from what is above it, so one wrong margin is one finding and not one for everything below. The same difference on several texts or at both sizes is one finding too. No AI model is used and nothing leaves QAMind, so the same page always gives the same answer.

- The design has to come from Figma or from a Figma JSON file. Pictures alone hold no measurements. Import designs again that were added before this existed, to include line height and letter spacing.
- For a page behind a sign-in, write the steps in the language of browser tests. Values such as `{{password}}` come from the variables under **Runs**.
- When the page shows other data than the design, tick that box. Then only the look of the texts is compared.
- The page is opened from the `runner` container. A font that is only installed on people's own computers is missing there.

### Security scans

A scan looks at up to four things, and sorts what it finds by the [OWASP Top 10 of 2025](https://top10.owasp.org/2025/0x00_2025-Introduction/):

1. **Passwords and keys** in the code. They are masked before anything is saved.
2. **Packages.** Exact versions are read from lock files. Known vulnerabilities are looked up at [osv.dev](https://osv.dev) only if you tick that box for the scan, and only names and versions are sent. If the site can't be reached, the check counts as not done.
3. **Code**, by known patterns of mistakes. A model, if there is one, reads the code too, without the secrets, and findings whose quote isn't in the code are thrown away.
4. **The running application**, with at most 400 requests one after the other: sign-in, wrong and forged tokens, injection, open files, headers, cookies, errors that tell too much. With a variable `other_token`, the token of a second test account, it also checks that people can't open each other's data.

The code comes from a ZIP file, which is deleted after the scan, or from a change. Categories that could not be checked say so. A scan finds known kinds of mistakes and doesn't replace a penetration test.

**Permission.** Load tests and checks of the running application need an owner to allow them under **Settings**. The permission is for the addresses at that moment and ends when someone changes them. QAMind's own services are always refused.

### Sign-off of a release

The agent collects what all others found in eleven areas, compares it with the quality gates, and recommends:

- **NO-GO** when a required area failed, or when nobody looked at it.
- **GO WITH CONDITIONS** when everything required is met, but something else failed, is missing or is out of date. Each condition says what to do.
- **GO** when everything is met.

Evidence from before the latest change, or older than the limit, counts as out of date. Findings that someone marked as **Wrong**, and bugs marked as **Not a bug**, don't count, and the report lists those findings. Fixed rules decide, never a model, so the same evidence always gives the same answer.

It can bring the evidence up to date first: tests, then a security scan, then a load test, one after the other, so that the load disturbs nothing. An owner then approves the release or not. Going against the recommendation needs a reason. The report can be exported as one file. The dashboard and build pipelines work as before and don't use these gates.

### Build pipelines

An owner creates a key under **Settings**, where **Set up a pipeline** has the lines for GitHub Actions, GitLab CI and the command line. The pipeline downloads `qamind.py` from your own QAMind. It needs only Python 3.9 and git. It sends the diff, runs the chosen tests, writes a JUnit report, and ends with 0 when enough tests pass, 1 when not, and 2 when they could not run. If nothing fits the change, every test runs.

QAMind tests the application at the address in the project, so the pipeline has to deploy the change there first. A key can plan and run tests in its own project and read their results. It can't change where tests run. Machines of GitHub or GitLab can't reach a QAMind on your own computer, so use a self-hosted runner for that.

### Dashboard

A release is **ready** when enough tests pass, every automated test has run, no serious bug is open, and the tests for the latest change passed after it was added. Owners set the first and third under **Settings**. When something isn't known yet, the dashboard says so instead of guessing.

### Learning

**Right** and **Wrong** on a result, with a reason if you like, go to the model with its next request in the same project. So do bugs marked as **Not a bug**, and severities that someone corrected. The dashboard shows how often people agreed with each agent, and everything it learned, which you can remove. Nothing is trained and nothing is shared between projects. Fixed rules don't read these notes, but regression planning always uses which files made which tests fail.

### Retries

Steps are checkpointed. If the model provider or the worker fails, the retry continues after the last finished step.

| Where | What |
| --- | --- |
| `backend/app/agents/requirements/` | the agent: prompts, schema, graph, fixed rules |
| `backend/app/agents/design/` | the design agent: layers, measurements, tokens, score |
| `backend/app/agents/test_cases/`, `api_tests/` | the agents that write tests |
| `backend/app/testing/` | the test language, API descriptions, carrying out a test, exports |
| `backend/app/runner.py` | test runs: parallel, retries, files |
| `backend/app/demo.py` | the demo bank |
| `backend/app/agents/failures/` | the agents for causes, bug reports and duplicates |
| `backend/app/bugs.py`, `trackers.py` | saving reports; GitHub, Jira and Azure DevOps |
| `backend/app/agents/regression/`, `changes.py` | regression planning; reading changes and test history |
| `backend/app/release.py` | release readiness and the dashboard's numbers |
| `backend/app/agents/performance/` | load generator, bottleneck rules, advice |
| `backend/app/agents/security/` | secrets, packages, code patterns, checks of the running application |
| `backend/app/agents/visual/`, `testing/capture.py` | what is on a page and in a design, matching both, measuring |
| `backend/app/agents/sign_off/` | evidence of every agent, quality gates, the recommendation |
| `backend/app/assessments.py`, `assessment_report.py` | starting and stopping these four, permission, their reports |
| `backend/app/learning.py` | feedback, and how it reaches the agents |
| `backend/app/routers/ci.py`, `ci_client.py` | what pipelines can do, and the script they run |
| `backend/app/figma.py` | reading files from Figma |
| `backend/app/llm.py` | everything specific to a model provider |
| `backend/app/knowledge.py` | passages, embeddings and search |
| `backend/app/tasks.py` | background jobs |
| `backend/app/routers/` | the HTTP API, documented at http://localhost:8000/api/docs when run locally |
| `frontend/src/features/` | the pages, one folder for each part of the product |
| `frontend/src/components/` | what the pages share: `ui` (buttons, tables, dialogs), `charts`, `layout` (sidebar, command palette) and `shared` |
| `frontend/src/app/` | addresses and page titles only, and `globals.css` with every colour, shadow and animation |

A new agent follows the same pattern: a folder under `agents/`, nodes wrapped in `logged_step`, and an actor in `tasks.py`.

## The interface

Everything works with a keyboard, in light and dark, and from a phone to a wide screen. Animations stop for people who turned motion off on their computer.

| Keys | What |
| --- | --- |
| Ctrl K, or Cmd K on a Mac | search the project, go anywhere, or start something |
| G, then a letter | go to a page, such as G T for tests |
| / | the search box of the page |
| [ | make the sidebar small or large |
| ? | all shortcuts |

**Customize** on the dashboard puts the widgets in your own order. The order, the theme and the view of the bug list are kept in the browser, not in your account.

Colours are tokens in `frontend/src/app/globals.css`, once for light and once for dark. The colours of charts were checked for colour-blind readers, so check again after changing them.

## Accounts and access

People have a role in each project. Viewers read, editors also add documents, designs and changes, run the agents and tests, judge results and send bugs to the tracker, owners also connect Figma and the tracker, set where tests run and what a release needs, allow load and security tests, approve releases, create pipeline keys, manage people and settings and see the activity log. Someone outside a project can't tell that it exists.

Sign-up doesn't verify email addresses. Before QAMind is reachable from the internet, set `QAMIND_ALLOW_SIGNUP=false` and use single sign-on, or add people yourself:

```sh
docker compose run --rm api python -m app.cli create-user ana@example.com "Ana Pereira"
```

### Single sign-on

QAMind works with OpenID Connect providers. To try it with the bundled Keycloak, uncomment the `QAMIND_OIDC_` lines in `.env` and run `docker compose --profile sso up -d --wait`. Sign in as `dana` with `dana-dev-password`. That realm is for development only.

If someone already has a password account with the same verified email, their first single sign-on takes that account over and turns its password off.

## Before a real deployment

- Change the service passwords in `.env` before the first start.
- Serve it over HTTPS and set `QAMIND_PUBLIC_URL` to that address.
- Back up the `postgres` and `storage` volumes. The vectors can be rebuilt with `docker compose run --rm api python -m app.cli reindex`.

## Develop

```sh
docker compose up -d --wait postgres redis rabbitmq qdrant storage

cd backend && ln -s ../.env .env && uv sync
uv run python -m app.cli migrate
uv run uvicorn app.main:app --reload      # terminal 1
uv run dramatiq app.tasks --processes 1   # terminal 2
uv run --with-requirements requirements-runner.txt playwright install chromium
uv run --with-requirements requirements-runner.txt dramatiq app.runner --queues runs --processes 1 --threads 1  # terminal 3

cd frontend && npm install && npm run dev # terminal 4
```

Tests:

```sh
cd backend && uv run --with-requirements requirements-runner.txt pytest  # needs the services above
cd frontend && npx playwright install chromium && npm run e2e            # needs the whole application and the demo profile
```

After changing `backend/app/models.py`: `uv run alembic revision --autogenerate --rev-id 0010 -m "what changed"`.

## Differences from the specification

- **Storage.** The spec names MinIO, which is no longer maintained. This uses SeaweedFS through the same S3 protocol, so another S3 service works too.
- **Speed.** The spec asks for analysis in under 5 seconds. The interface responds right away, but a model needs longer than that to review a real document, so analyses run in the background with visible progress.
- **Vector search.** Qdrant only. FAISS would do the same job.

## What is not here yet

- Reading a whole repository. Regression planning sees the changed lines, so it can miss what depends on them elsewhere.
- Comments on pull requests. The result is in the pipeline's log and summary.
- Messages to Slack or Teams.
- Reading the contents of videos when a test fails. The screenshot is read.
- News from the tracker about bugs you sent. Set their status in QAMind too.
- Comparing screenshots with an earlier run. Visual test cases are for a person to carry out.
- In visual comparisons: whether two icons or photos look alike, shadows, gradients, hover and focus states, and widths between the sizes in the design. The sign-off doesn't weigh their findings yet.
- Load from more than one computer, and load tests in a browser. Pages are loaded without their scripts and pictures.
- Security checks that sign in through a web page. They use the API description and the variable `token`.
- Accessibility checks of the built application. The sign-off uses the design reviews and your accessibility tests.
- Browsers other than Chromium.
- Figma variables, which Figma only offers to Enterprise plans. Export them as a tokens file instead.
- Keyboard order in designs. A Figma file doesn't hold it, so the test cases cover it instead.
- Importing from Jira and Confluence. Paste the text instead.
- Scanned PDFs. Pages need a text layer.
- Metrics and distributed tracing. There are structured logs, `/api/health`, `/api/ready` and a log of every agent step.
- Measured accuracy. The spec's target of 90% needs a set of requirements documents with agreed findings to measure against.
