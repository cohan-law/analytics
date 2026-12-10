"""Reads GA4 through the Data API, signed in without any key file.

Vercel gives every function run a short-lived OIDC token (x-vercel-oidc-token).
Google's Security Token Service trades it for a Google token through the workload
identity pool, which then acts as the ga-reader service account. That account is a
Viewer on the GA4 property and can do nothing else.
"""

from __future__ import annotations

import os

import requests
from google.auth import identity_pool
from google.auth.transport.requests import Request

SCOPE = "https://www.googleapis.com/auth/analytics.readonly"


class _VercelToken(identity_pool.SubjectTokenSupplier):
    def __init__(self, token: str):
        self._token = token

    def get_subject_token(self, context, request):
        return self._token


def credentials(oidc_token: str):
    audience = (
        f"//iam.googleapis.com/projects/{os.environ['GCP_PROJECT_NUMBER']}/locations/global/"
        f"workloadIdentityPools/{os.environ.get('GCP_POOL', 'vercel')}/providers/{os.environ.get('GCP_PROVIDER', 'vercel')}"
    )
    creds = identity_pool.Credentials(
        audience=audience,
        subject_token_type="urn:ietf:params:oauth:token-type:jwt",
        token_url="https://sts.googleapis.com/v1/token",
        subject_token_supplier=_VercelToken(oidc_token),
        service_account_impersonation_url=(
            "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
            f"{os.environ['GCP_SERVICE_ACCOUNT']}:generateAccessToken"
        ),
        scopes=[SCOPE],
    )
    creds.refresh(Request())
    return creds


def run_report(creds, body: dict) -> dict:
    prop = os.environ["GA4_PROPERTY_ID"]
    r = requests.post(
        f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport",
        json=body,
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"GA4 runReport {r.status_code}: {r.text[:300]}")
    return r.json()
