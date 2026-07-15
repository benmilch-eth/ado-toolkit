"""ado-toolkit — lightweight Azure DevOps automation for TPMs on a customized ADO process."""
from .client import AdoClient, AdoError
__all__ = ["AdoClient", "AdoError"]
__version__ = "0.1.0"
