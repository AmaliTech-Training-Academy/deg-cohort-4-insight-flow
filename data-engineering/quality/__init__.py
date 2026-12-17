"""Data quality step of a pipeline run (Prince): reconciliation.

The ETL worker (etl/worker.py) calls reconcile_run(run_id) after run_pipeline has loaded
the warehouse. It returns None when the totals add up and raises ReconciliationError
when they do not. (Validation stays in the backend: backend/app/services/validation.py.)
"""
from quality.reconcile import ReconciliationError, reconcile_run

__all__ = ["ReconciliationError", "reconcile_run"]