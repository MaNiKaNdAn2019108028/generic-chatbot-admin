"""Validation for partner-configured API integrations before publication."""

import re
from urllib.parse import urlsplit


CAPABILITY_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
PATH_PLACEHOLDER_PATTERN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def validate_integrations(integrations):
    """Reject unsupported or malformed integrations before knowledge staging.

    Only public GET integrations are currently supported. Authenticated APIs
    must remain disabled until trusted customer identity and server-side,
    per-customer authorization are integrated into the runtime.
    """
    if not isinstance(integrations, list):
        raise ValueError("API integrations must be a list.")

    seen_capabilities = set()

    for item in integrations:
        if not isinstance(item, dict):
            raise ValueError("Each API integration must be an object.")

        capability = item.get("capability")
        if (
            not isinstance(capability, str)
            or not CAPABILITY_PATTERN.fullmatch(capability)
        ):
            raise ValueError("An API integration capability name is invalid.")

        if capability in seen_capabilities:
            raise ValueError("API integration capability names must be unique.")
        seen_capabilities.add(capability)

        endpoint_url = item.get("url")
        if not isinstance(endpoint_url, str) or not endpoint_url.strip():
            raise ValueError("An API integration endpoint URL is required.")

        endpoint_url = endpoint_url.strip()
        parsed_url = urlsplit(endpoint_url)
        if (
            parsed_url.scheme.lower() not in {"http", "https"}
            or not parsed_url.hostname
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.fragment
        ):
            raise ValueError(
                "An API endpoint must be a valid HTTP(S) URL without embedded credentials or a fragment."
            )

        method = item.get("method")
        if not isinstance(method, str) or method.upper() != "GET":
            raise ValueError("Only GET API integrations are supported.")

        access_type = item.get("accessType")
        if access_type not in {"public", "authenticated"}:
            raise ValueError("An API integration access type is invalid.")

        if access_type == "authenticated":
            raise ValueError(
                "Authenticated API integrations are not supported yet. "
                "Remove this integration until trusted customer identity "
                "and per-customer authorization are configured."
            )

        # Fail early on malformed path placeholders instead of discovering them
        # only after a configuration has been published.
        without_valid_placeholders = PATH_PLACEHOLDER_PATTERN.sub("", endpoint_url)
        if "{" in without_valid_placeholders or "}" in without_valid_placeholders:
            raise ValueError("An API URL contains an invalid parameter placeholder.")
