# Bug Report – InsightFlow

**Project:** InsightFlow, Team 2, Cohort 4 (Phase 1 Group Project)  
**Sprint:** 14 to 18 December 2026  
**Prepared by:** Annick Ujeneza, QA Engineer  
**Date:** 17 December 2026  
**Version:** 1.0

## 1. Summary

*The bugs found by the QA test suite during the sprint, logged as GitHub Issues as described in the Test Plan (section 11, Defect Management).*

Three bugs were found while building and running the automated pytest suite (ingestion, ETL, metric, API and end-to-end tests). Each one is a GitHub Issue labelled *bug* with a severity label, linked to its requirement card on the GitHub Projects board, and the developer was notified on Slack. One bug is fixed and retested. The other two are Low-severity risks and have been moved to the next sprint.

| Issue | Title | Severity | Status | Assigned to | Card |
|---|---|---|---|---|---|
| #135 | CI backend job does not start data-postgres, so every pipeline run fails | **High** | Done: fixed and retested | Clement (DevOps) | #40 |
| #140 | Empty feedback comment is stored as the text “NaN” when pandas 3 is installed | **Low** | Moved to next sprint | David | #41 |
| #141 | Backend and data-engineering pin conflicting versions of SQLAlchemy and python-dotenv | **Low** | Moved to next sprint | Aline, David | #41 |

**Totals:** 3 bugs in total: 1 High (fixed) and 2 Low (moved to the next sprint). No Critical or Medium bugs were found. The latest CI runs on develop (#147, #148) pass all three jobs: backend, data engineering and frontend.

**Severity scale** (from the Test Plan):  
**Critical**: wrong data in the warehouse, data loss or security failure with no workaround.  
**High**: a main feature is missing or broken.  
**Medium**: a rule is broken but a workaround exists.  
**Low**: cosmetic or a risk; numbers are not affected today.

## 2. Bug #135: CI backend job does not start data-postgres

*Every pipeline run in the backend CI job ended as “failed” at the ingestion step.*

| Field | Detail |
|---|---|
| GitHub Issue | #135 (labels: bug, severity: high) |
| Severity | **High**: the main ingestion feature could not be tested in CI; every run failed |
| Status | Done: fixed in PR #133, retested, closed |
| Reported by / date | Annick Ujeneza (QA), 17 Dec 2026 |
| Assigned to | Clement (DevOps) |
| Linked card | #40 (ingestion tests) |
| Environment | GitHub Actions, ubuntu-latest, Python 3.14, Docker Compose (backend job of ci.yml) |
| Found by | ING-08, ING-09, ING-10, ING-17, ING-17b (tests/backend/ingestion/test_csv_ingestion.py) |

### Description

The backend is configured (.env.example) to read inventory from the **data-postgres** database through INVENTORY_DATABASE_URL. The CI backend job only started *postgres*, *redis* and *backend*, so data-postgres never ran. When a run collects its sources, reading inventory fails and the whole run is marked “failed”, so no uploaded file ever got past ingestion.

### Steps to reproduce

1. CI backend job starts the stack: `docker compose up -d --build --wait postgres redis backend`
2. .env is copied from .env.example, which sets INVENTORY_DATABASE_URL to data-postgres
3. As admin, upload `pos_sales_valid.csv` and `feedback_valid.csv`, then POST /api/ingestion/runs
4. Poll GET /api/ingestion/runs/{run_id} until the run finishes

### Test data

tests/backend/data/pos_sales_valid.csv (5 rows) and feedback_valid.csv (3 rows); also pos_sales_missing_value.csv, pos_sales_bad_types.csv, pos_sales_duplicates.csv and pos_sales_fixable.csv (3 rows each).

### Expected result

The run reaches **validated** (or loaded / reconciled) and pos_sales_rows = 5.

### Actual result

The run status is **failed** and pos_sales_rows is null. 6 tests failed (CI run on PR #132):

```
tests/backend/ingestion/test_csv_ingestion.py::test_ing17_run_stores_every_uploaded_row_raw FAILED
E   AssertionError: {'run_id': 'f7b5505e-...', 'status': 'failed', ...}
E   assert 'failed' in {'loaded', 'reconciled', 'validated'}
test_ing17b_an_upload_is_used_by_one_run_only FAILED
E   assert None == 5
test_ing08_to_10_bad_rows_are_stored_raw[...] FAILED  (4 files)
============= 6 failed, 75 passed, 3 skipped in 262.97s =============
```

### Fix and retest

Fixed by Clement in PR #133 (“chore: Run data-postgres in ci”): data-postgres was added to the compose line (`postgres redis data-postgres backend`). Retested: CI runs #147 and #148 are green and the six tests pass. Issue closed.

## 3. Bug #140: Empty feedback comment stored as “NaN” with pandas 3

*A risk of wrong data in the warehouse that is hidden today only by a version pin.*

| Field | Detail |
|---|---|
| GitHub Issue | #140 (labels: bug, severity: low) |
| Severity | **Low**: no wrong data today; becomes wrong warehouse data if pandas is upgraded |
| Status | Moved to next sprint |
| Reported by / date | Annick Ujeneza (QA), 17 Dec 2026 |
| Assigned to | David (Data Engineer, ETL) |
| Linked card | #41 (ETL and metric tests) |
| Environment | Local: Python 3.14, PostgreSQL warehouse and staging databases, pandas 3.x |
| Found by | ETL-04h (tests/data_engineering/etl/test_pipeline_run.py) |

### Description

When the ETL loads a feedback row whose comment is empty, pandas 3 turns the missing value into the text **“NaN”**, and that text is written to fact_feedback.comment instead of NULL. It works today only because data-engineering/requirements.txt pins `pandas==2.3.3`. Anyone who upgrades pandas would put wrong comments in the warehouse without any error message.

### Steps to reproduce

1. `pip install "pandas>=3"`
2. Set WAREHOUSE_URL and a local STAGING_DATABASE_URL (database name containing “staging”)
3. `pytest tests/data_engineering/etl/test_pipeline_run.py -k etl04h`

### Test data

QA staging rows created by the test (customers 9901–9907); one feedback row has an empty comment.

### Expected result

fact_feedback.comment **IS NULL** for that row.

### Actual result

fact_feedback.comment = **'NaN'** (text). ETL-04h fails on pandas 3 and passes on pandas 2.3.3. David's own ETL unit test fails the same way on pandas 3.

### Suggested fix

In transform.py, convert missing values to None explicitly before loading, so the result does not depend on the pandas version. Retest: ETL-04h on pandas 2.3.3 and on pandas 3.

## 4. Bug #141: Conflicting package versions between backend and data engineering

*The two parts of the project cannot be installed in one Python environment without a conflict.*

| Field | Detail |
|---|---|
| GitHub Issue | #141 (labels: bug, severity: low) |
| Severity | **Low**: no effect on data or features; affects setting up the full test suite |
| Status | Moved to next sprint |
| Reported by / date | Annick Ujeneza (QA), 17 Dec 2026 |
| Assigned to | Aline (Backend) and David (Data Engineering) |
| Linked card | #41 (ETL and metric tests) |
| Environment | Local virtual environment, Python 3.14, pip |
| Found by | Installing requirements for the full QA suite (backend + data_engineering + e2e) |

### Description

| Package | backend/requirements.txt | data-engineering/requirements.txt |
|---|---|---|
| SQLAlchemy | 2.1.10 | 2.0.44 |
| python-dotenv | >= 1.2.2 | 1.2.1 |

The two files pin different versions, so pip reports a dependency conflict when both are installed, and whichever is installed last wins. CI avoids the problem only because each part has its own job; the end-to-end suite, which uses both the backend API and the warehouse code, needs them in one environment.

### Steps to reproduce

1. Create a fresh virtual environment
2. `pip install -r backend/requirements.txt -r data-engineering/requirements.txt`

### Expected result

Both install together, so one environment can run the whole QA suite (backend, data_engineering, e2e).

### Actual result

pip reports a dependency conflict for SQLAlchemy and python-dotenv.

### Suggested fix

Agree on one SQLAlchemy version and one python-dotenv version and use them in both requirements files. Retest: install both files in a clean environment and run `pytest` from the repository root.

## 5. Next steps

*What happens to the open bugs.*

- #140 and #141 have been moved to the next sprint. They stay open on the GitHub Projects board until they are fixed.
- When a fix is ready, QA retests it (ETL-04h for #140; a clean install and a full pytest run for #141) and closes the issue if the tests pass.
- Any new bug found in later test runs will be added to this report in the same format.
