# Test Plan – InsightFlow

**Project:** InsightFlow, Team 2, Cohort 4 (Phase 1 Group Project)  
**Sprint:** 14 to 18 December 2026  
**Prepared by:** Annick Ujeneza, QA Engineer  
**Date:** 17 December 2026  
**Version:** 1.1

## 1. Introduction

*What is being tested and why this document exists. A test plan is the “game plan” for testing: what we test, how, who does it, when, and when we stop.*

This plan describes how InsightFlow, a retail business intelligence pipeline, is tested. Data comes in from uploaded CSV files (POS sales and customer feedback), an online orders feed and an inventory database. It is validated, loaded into a star schema warehouse and turned into business metrics that a REST API serves to a React dashboard. All QA testing is automated with pytest and runs against the real application started with Docker Compose. The backend and data engineering tests also run in GitHub Actions on every pull request. Test tasks and bug reports are tracked on the team’s GitHub Projects board.

| Item | Detail | Meaning |
|---|---|---|
| Purpose | Describe the scope, approach, resources, schedule and exit rules for testing InsightFlow with pytest | Why we are testing |
| Application under test (AUT) | InsightFlow: FastAPI back end (Python 3.14), PostgreSQL databases (application, warehouse and inventory source), Redis queue, ETL worker (Pandas and SQLAlchemy) and a React dashboard, all run with Docker Compose. Built from scratch by Team 2 during the sprint | The system being tested |
| Source of requirements | Project brief “InsightFlow – Team 2” (MVP requirements and role deliverables) and the Product Owner’s user stories US-01 to US-15 (Japhet Rwamugema) | Where the rules we test against come from |

## 2. Test Objectives

*The goals of testing: what we want to prove works.*

| Objective | Detail | Meaning |
|---|---|---|
| Ingestion | Confirm that uploaded POS sales and feedback CSV files are checked and stored row by row, and that online orders and inventory records are ingested in the same run when the server has those sources configured | Does data get into the system from every source? |
| Pipeline flow | Confirm that a run moves through its statuses in order (running, ingested, validated, loaded, reconciled), that only one run can be active, and that an admin can close a stuck run | Does a run finish correctly? |
| ETL & warehouse | Confirm the star schema structure, keys and constraints; that loaded rows match the source data; that re-running a load adds no duplicate rows; and that warehouse totals match the data team’s manifest | Is the warehouse complete and correct? |
| Business metrics | Confirm daily revenue, top 5 products, customer satisfaction, inventory turnover and regional comparison match values QA works out separately | Are the numbers right? |
| API & security | Confirm the endpoints return the right status codes and data, reject invalid requests, and enforce JWT login and the ADMIN / USER roles | Does the API behave and is it protected? |
| Automation & CI | Keep a pytest suite that runs against the Docker Compose stack and in GitHub Actions on every pull request into develop | Can the checks be repeated quickly and reliably? |
| Business goal | Give the Product Owner confidence that the figures shown to retail managers are accurate before the demo | Why this matters to the business |

## 3. Scope

*The boundary of testing: what we WILL test (in scope) and what we will NOT test (out of scope).*

### In scope

- **CSV ingestion**: upload checks for POS sales and feedback files (empty file, header only, missing column, not a CSV, binary content, file over 10 MB, columns in any order); bad rows (missing values, wrong types, duplicates) stored raw for validation
- **Ingestion runs**: run trigger, status, history and paging; one active run at a time; admin closing a run; orders and inventory row counts when those sources are configured
- **ETL pipeline & warehouse**: star schema tables, 12 foreign keys and 13 check constraints; seeded dimensions; ETL runs logged per table; failed loads rolled back; idempotent re-runs; warehouse totals against the manifest
- **Business metrics**: the five metric calculations, including date and region filters, and the warehouse revenue total
- **REST API**: login, refresh, logout and logout-all, tampered or wrong tokens, login rate limit, disabled users, user management, ingestion endpoints and the five metrics endpoints
- **Authorisation**: ADMIN vs USER access on every ingestion and user-management endpoint
- **End to end**: the data team’s sample files uploaded through the API, followed until the run is reconciled, then checked in the warehouse and through the metrics API

### Out of scope

- Performance, load and stress testing
- Penetration testing (only authentication and role rules are checked)
- Manual testing and UI tests of the dashboard screens: the brief specifies pytest tests; the dashboard is checked in CI by lint and build only
- Rule-by-rule tests of the validation code: QA checks validation through its results (rows loaded and rejected per source against the manifest)
- Fetching orders from a live orders API and the behaviour when a source is unreachable: moved to the next sprint, after DevOps adds a mock source
- Real external retail systems: all sources use the data team’s generated sample data

*Reason: these are not MVP requirements in the brief, are covered elsewhere, or need tools or time beyond a one-week sprint.*

## 4. Test Coverage

*The parts of the application that are tested, taken from the MVP requirements and the user stories.*

| Area | Owner (developer) | What is covered |
|---|---|---|
| CSV upload and ingestion runs | Aline | Upload checks, raw storage of every row, run statuses, one active run, closing a run, run history |
| Orders and inventory sources | Aline / Clement | Row counts per run against the manifest when the server has the source configured |
| Auth system & user management | Aline | Login, tokens, refresh rotation, logout, rate limit, roles, disabled users, creating and editing users |
| Sample data and validation | Prince | Loaded and rejected row counts per source, and totals, against his manifest |
| Star schema & ETL | David | Tables, keys, constraints, seeded dimensions, run log, rollback, idempotent loads, source and run kept on every fact row |
| Reconciliation | Prince / David | A full run reaches “reconciled” and warehouse totals match the manifest |
| Business metrics | Olivier | Five metrics against hand-worked expected values and QA’s own cleaning of the sample data |
| Metrics endpoints | Aline / Olivier | Access rules and values returned for daily revenue, top products and regional comparison |
| Docker & CI | Clement | Stack starts with Docker Compose; QA tests run in GitHub Actions and a failing test blocks the pull request |

Coverage is tracked on the GitHub Projects board: QA test tasks #39 to #43 list their checks as checkboxes, and bug issues are linked to their card.

## 5. Test Approach / Strategy

*HOW we test: the levels, kinds of tests and methods used.*

| Area | Approach | Meaning |
|---|---|---|
| Test levels | **API tests** against the running backend; **ETL and warehouse tests** against the real warehouse database; **metric tests** of the calculation code; **end-to-end tests** from file upload to the value returned by the metrics API | How big a piece is tested at once |
| Test types | Functional (positive and negative), input validation, authentication and authorisation, data reconciliation, metric accuracy, idempotency | The kinds of checks |
| Techniques | Requirement-based tests (at least one per requirement); equivalence partitioning for file contents and field values (valid, missing, wrong type); boundary values (zero and negative amounts, ratings outside 1 to 5, file size limit, paging limits); **independent verification**: QA works out expected metric values by hand on a small dataset and cleans the sample data separately, then compares | QA works out the expected answer separately instead of trusting the code |
| Automation | Python 3.14, pytest and httpx. Tests in the repository’s *tests/* folder, split into *backend*, *data_engineering* and *e2e*; shared set-up in *conftest.py* fixtures (API client, admin and user logins, warehouse connection); *parametrize* for data-driven cases; small CSV files under *tests/backend/data/*. Test rows use QA- ids so they never mix with real data, and are cleaned up afterwards | A program repeats the checks quickly; fixtures keep set-up in one place |
| Containers and CI | Tests run against the Docker Compose stack. GitHub Actions runs the backend tests (with REQUIRE_API=1, so a dead API fails instead of skipping) and the data engineering tests on every pull request into develop. The end-to-end tests, the ETL pipeline-run tests (they need a staging database) and the rate-limit test are run locally | The same environment everywhere, and results on every change |
| Risk analysis | **High:** wrong metric values, duplicate rows after re-runs, data lost between source and warehouse, endpoints reachable without a valid token or role. **Medium:** bad rows accepted without being recorded, filters returning the wrong region or dates. High-risk areas were tested first | Testing the riskiest things first |

### Project risks and mitigations

| Risk | Mitigation used |
|---|---|
| Features arrive late in the sprint | Tests written from the requirements first and run as soon as each pull request was ready |
| Sample data changes when the generator is updated | Expected totals are read from the data team’s manifest file instead of being typed into the tests |
| Tests depend on shared data | QA test rows use QA- ids and are removed after the test; each run starts by closing any active run |
| Login rate limit (5 per minute) slows the suite | One shared login per test session; a login that gets 429 waits for Retry-After and tries again; the rate-limit test runs on its own |
| A library upgrade changes results | pandas pinned to the same version as data engineering (2.3.3); the risk is logged as bug #140 |
| CI environment differs from local | CI settings checked when a job failed (warehouse address, data-postgres service) and fixed with DevOps |
| One QA engineer for the whole team | Risk-based order: auth, ingestion, ETL and metrics first; developers share data contracts and review test pull requests |

## 6. Resources, Roles & Communication

*WHO does what in testing, and how the team communicates.*

| Role | Name | Responsibilities |
|---|---|---|
| QA Engineer | Annick Ujeneza | Test plan; ingestion, ETL, metric, API and end-to-end tests in pytest; bug reports and retesting |
| Backend Developer (Ingestion & API) | Aline Niyonizera | Ingestion, auth, ingestion and metrics API; fixes related bugs; shares endpoint contracts |
| Backend Developer (Dashboard) | Taylor Chongo | Reporting dashboard; fixes dashboard bugs |
| Data Engineer A (Pipeline & Warehouse) | David Bonfils Kamanda | Star schema, ETL, idempotent loads, migrations; shares schema documentation |
| Data Engineer B (Analytics) | Olivier Kwizera | Business metrics and regional analysis; shares metric definitions |
| Data Engineer C (Data Quality) | Prince Dushimimana | Sample data generator and manifest, validation rules, reconciliation |
| DevOps Engineer | Clement Nsengiyumva | Docker Compose, GitHub Actions jobs, test environment configuration |
| Product Owner | Japhet Rwamugema | Agrees scope and decides on open bugs |
| Scrum Master | David Bonfils Kamanda | Runs the daily standup and removes blockers raised by QA |
| Reviewer (QA work) | Kevine Uwisanga | Reviews QA deliverables and test pull requests |

### Communication

| Channel | Used for |
|---|---|
| GitHub | Projects board (test tasks and bug status), Issues (bug reports), pull requests and code review, GitHub Actions results |
| Slack | Day-to-day chat, notifying developers of new bugs and fixes ready for retest, CI failures and blockers |
| Email | Formal communication with the Product Owner |

## 7. Test Environment & Test Data

*WHERE testing happens: the machines, services and example data used.*

| Item | Detail | Meaning |
|---|---|---|
| Hardware / OS | QA laptop (Windows) for local runs; GitHub-hosted Ubuntu runners for CI | The computers tests run on |
| Application stack | Python 3.14, FastAPI, PostgreSQL, Redis, Pandas 2.3.3, SQLAlchemy; React dashboard; all services in Docker Compose | What the system is built with |
| Environments | **Local**: the full Docker Compose stack, plus a local staging database for the ETL pipeline-run tests. **CI**: GitHub Actions starts the needed services with the same Docker Compose file | Where tests are executed |
| Test accounts | The default ADMIN and USER accounts created by the seed script, plus short-lived accounts the tests create for logout and disabled-user checks | Who we log in as |
| Test data | Small QA CSV files (valid, empty, missing column, missing value, wrong types, duplicates, untidy formats, extra and reordered columns, not a CSV); the data team’s generated sample files and manifest (514 sales, 214 feedback and 206 inventory records loaded; 90 days; 5 products; 4 regions) | The example data fed into the system |
| Expected results | Worked out by QA by hand for the small dataset, and by QA’s own cleaning of the sample files; totals compared with the manifest | How we know the right answer |
| Data reset | QA rows are tagged and deleted after each test; active runs are closed before and after ingestion tests | Tests do not affect each other |

## 8. Tools

*The software used to organise and carry out the testing.*

- **Test tracking:** GitHub Projects board (QA test tasks and their status); GitHub Issues (bug reports with severity labels)
- **Automation:** Python 3.14, pytest, httpx (API calls), SQLAlchemy and psycopg2 (warehouse checks), Pandas (independent cleaning of the sample data)
- **Containers and CI:** Docker, Docker Compose, GitHub Actions
- **Version control:** Git and GitHub, feature branches (feature/...) and pull requests into develop
- **Communication:** GitHub, Slack, email

## 9. Schedule

*WHEN each activity happens. The sprint runs from 14 to 18 December 2026.*

| Day | Goal | QA work |
|---|---|---|
| Day 1 – Setup & Foundation | Plan and prepare | Test plan written and reviewed; data contracts, schema and metric definitions collected; tests/ folder, conftest.py and pytest settings set up |
| Day 2 – Core Features | Start automation | QA CSV files; ingestion tests and auth/API tests on the finished endpoints |
| Day 3 – Integration & Testing | ETL, metrics and end to end | Warehouse and ETL tests; metric tests against QA’s own values; end-to-end tests; tests updated when the run flow and sample data changed |
| Day 4 – Polish & Preparation | Final run and reporting | QA tests merged into develop and running in CI; full test run; bug reports logged; retest of fixes; results shared; demo preparation |

Moved to the next sprint: tests for a live orders API and for unreachable sources, and the retest of bugs #140 and #141.

## 10. Entry, Suspension & Exit Criteria

*The rules for when testing can START, when it should PAUSE and CONTINUE, and when it is FINISHED.*

### Entry criteria – testing of a feature can start when:

- This test plan is reviewed by Kevine Uwisanga
- The requirements are agreed and the QA test tasks are on the GitHub Projects board
- The feature is merged into develop and the application starts with Docker Compose
- The data contracts, schema and metric definitions needed for that feature are shared

**Suspension criteria** – pause testing when the application or a database will not start, or a blocking bug stops a whole area (for example, nobody can log in or no run can finish).

**Resume testing when** – the environment is back, or the blocking bug is fixed and the login and ingestion tests pass again.

### Exit criteria – testing is complete when:

- Every QA test task on the board has its tests written and run
- The five business metrics match QA’s own expected values
- Every failed test is linked to a bug report
- The backend and data engineering tests pass in GitHub Actions
- No Critical or High bug is open without a decision from the Product Owner

## 11. Defect Management

*How bugs are recorded, followed up and closed. A defect (bug) is something that does not work as it should.*

Bugs are logged as GitHub Issues with the label *bug* and a severity label, linked to the QA test card on the GitHub Projects board. Each issue contains: title, steps to reproduce, test data used, expected result, actual result, the failing pytest test and its output. The developer is told on Slack.

### Bug life cycle – the board columns a bug moves through:

- **To do** – QA logs the bug and assigns it to the developer who owns that area
- **In progress** – the developer fixes it in a pull request that references the issue
- **Retest** – QA reruns the pytest test against the fix
- **Done** – the test passes and the issue is closed, or it goes back to In progress if it still fails

| Severity – how BAD the problem is | Meaning / InsightFlow example |
|---|---|
| Critical | Wrong data in the warehouse, data loss or a security failure with no workaround (e.g. revenue figure wrong; endpoints open without a token) |
| High | A main feature is missing or broken (e.g. every ingestion run fails) |
| Medium | A rule is broken but a workaround exists (e.g. a bad row is dropped without being recorded) |
| Low | Cosmetic issue or a risk; numbers are not affected today (e.g. a library upgrade could change stored values) |

## 12. Deliverables, Monitoring & Approvals

*The documents produced, how progress is checked, and who signs the plan off.*

| Deliverable (from the brief) | Details | Status on 17 Dec |
|---|---|---|
| Test Plan | This document | Done (version 1.1) |
| Ingestion Tests | CSV upload and run tests; orders and inventory row counts when those sources are configured | Done; live orders API and unreachable sources moved to next sprint |
| ETL & Metric Tests | Warehouse structure, ETL runs, idempotency, manifest totals; five metrics checked against QA’s own values | Done |
| API Tests | Auth, user management, ingestion and metrics endpoints | Done |
| End-to-end Tests | Sample files from upload to reconciled run, warehouse and metrics API | Done (run locally) |
| Bug Reports | GitHub Issues #135, #140 and #141, and the Bug Report document | Done; #135 fixed, #140 and #141 moved to next sprint |

**Monitoring & control** – progress is shared at the daily standup, on Slack and on the GitHub Projects board. GitHub Actions shows test results on every pull request. If testing falls behind, high-risk areas (auth, ingestion, ETL, metrics) come first and scope is adjusted with the Product Owner.

### Approvals

| Role | Name | Signature | Date |
|---|---|---|---|
| Prepared by: QA Engineer | Annick Ujeneza |  |  |
| Reviewed by: Reviewer | Kevine Uwisanga |  |  |

## 13. Glossary

*Short meanings of the testing and data words used in this plan.*

| Term | Meaning |
|---|---|
| Data ingestion | Bringing data into the system from a source such as a CSV file, an orders feed or a database |
| ETL | Extract, Transform, Load: taking data from sources, reshaping it and saving it in the warehouse |
| Star schema | A warehouse design with fact tables (e.g. sales) linked to dimension tables (e.g. product, date, region) |
| Idempotent load | Running the same load twice gives the same result, with no duplicate rows |
| Reconciliation | Checking that totals in the source match totals in the warehouse |
| Manifest | The data team’s file listing how many rows each source has, how many are loaded and the expected totals |
| End-to-end test | A test that follows data through the whole system, from upload to the figure the API returns |
| Fixture (pytest) | Reusable set-up code, such as an API client or a logged-in user, given to tests that need it |
| Parametrize | Running one pytest test several times with different input data |
| Skipped test | A test pytest does not run because something it needs is missing, e.g. a database not available in CI |
| Independent verification | Working out the expected answer separately, then checking the system’s answer against it |
| JWT | JSON Web Token: the token a user receives at login and sends with each API request |
| CI (Continuous Integration) | Running the tests automatically every time code is changed |
| Severity | How bad a bug is |
