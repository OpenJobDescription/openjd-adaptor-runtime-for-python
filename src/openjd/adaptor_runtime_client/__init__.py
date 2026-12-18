# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from .action import Action
from .base_client_interface import (
    PathMappingRule,
)
from .http_client_interface import HTTPClientInterface

# ClientInterface is the name adaptors use. HTTPClientInterface is kept for backward compatibility.
ClientInterface = HTTPClientInterface

__all__ = ["Action", "PathMappingRule", "HTTPClientInterface", "ClientInterface"]
