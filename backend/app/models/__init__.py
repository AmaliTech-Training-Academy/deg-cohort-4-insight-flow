"""Import every model here so Alembic autogenerate can see all tables."""

from app.models.auth_session import AuthSession
from app.models.clean_staging import (
    CleanFeedback,
    CleanInventory,
    CleanOnlineOrder,
    CleanPosSale,
    RejectedRecord,
)
from app.models.data_source import DataSource
from app.models.pipeline_run import PipelineRun
from app.models.raw_staging import RawFeedback, RawInventory, RawOnlineOrder, RawPosSale
from app.models.refresh_token import RefreshToken
from app.models.uploaded_file import UploadedFile
from app.models.user import User, UserRole

__all__ = [
    "AuthSession",
    "CleanFeedback",
    "CleanInventory",
    "CleanOnlineOrder",
    "CleanPosSale",
    "DataSource",
    "PipelineRun",
    "RawFeedback",
    "RawInventory",
    "RawOnlineOrder",
    "RawPosSale",
    "RefreshToken",
    "RejectedRecord",
    "UploadedFile",
    "User",
    "UserRole",
]
