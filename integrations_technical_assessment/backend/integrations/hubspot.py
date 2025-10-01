"""hubspot.py

HubSpot OAuth2 integration and contact fetching module.
"""

import json
import secrets
import asyncio
from typing import List

import httpx
import requests
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse

from integrations.integration_item import IntegrationItem
from redis_client import add_key_value_redis, get_value_redis, delete_key_redis

# -------------------------
# HubSpot OAuth2 Configuration
# -------------------------
APP_CLIENT_ID = '213673a5-534f-4098-bbee-610060034141'
APP_CLIENT_SECRET = '76a138be-1ec8-427e-8c28-8fb20998e4b0'
OAUTH_SCOPES = 'crm.objects.contacts.read'

CALLBACK_URL = 'http://localhost:8000/integrations/hubspot/oauth2callback'
AUTH_URL = (
    'https://app.hubspot.com/oauth/authorize'
    f'?client_id={APP_CLIENT_ID}'
    f'&redirect_uri={CALLBACK_URL}'
    f'&scope={OAUTH_SCOPES}'
    '&response_type=code'
)

TOKEN_ENDPOINT = 'https://api.hubapi.com/oauth/v1/token'


# -------------------------
# OAuth Flow Functions
# -------------------------
async def authorize_hubspot(user_id: str, org_id: str) -> str:
    """Build the HubSpot authorization link with CSRF-protected state."""
    state_obj = {
        'state': secrets.token_urlsafe(24),
        'user_id': user_id,
        'org_id': org_id
    }
    encoded_state = json.dumps(state_obj)
    await add_key_value_redis(f'hubspot_state:{org_id}:{user_id}', encoded_state, expire=600)
    return f'{AUTH_URL}&state={encoded_state}'


async def oauth2callback_hubspot(request: Request):
    """Handle HubSpot callback: exchange code for tokens and save them temporarily."""
    error_msg = request.query_params.get('error')
    if error_msg:
        raise HTTPException(status_code=400, detail=error_msg)

    code = request.query_params.get('code')
    state_param = request.query_params.get('state')
    if not code or not state_param:
        raise HTTPException(status_code=400, detail='Missing code or state.')

    try:
        state_data = json.loads(state_param)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail='Invalid state format.')

    original_state = state_data.get('state')
    user_id = state_data.get('user_id')
    org_id = state_data.get('org_id')

    saved_state_json = await get_value_redis(f'hubspot_state:{org_id}:{user_id}')
    if not saved_state_json:
        raise HTTPException(status_code=400, detail='State not found or expired.')

    saved_state = json.loads(saved_state_json)
    if saved_state.get('state') != original_state:
        raise HTTPException(status_code=400, detail='State mismatch.')

    token_payload = {
        'grant_type': 'authorization_code',
        'client_id': APP_CLIENT_ID,
        'client_secret': APP_CLIENT_SECRET,
        'redirect_uri': CALLBACK_URL,
        'code': code
    }

    async with httpx.AsyncClient() as client:
        token_response, _ = await asyncio.gather(
            client.post(TOKEN_ENDPOINT, data=token_payload,
                        headers={'Content-Type': 'application/x-www-form-urlencoded'}),
            delete_key_redis(f'hubspot_state:{org_id}:{user_id}')
        )

    if token_response.status_code != 200:
        raise HTTPException(status_code=400, detail=f'Failed to get tokens: {token_response.text}')

    credentials = token_response.json()
    await add_key_value_redis(
        f'hubspot_credentials:{org_id}:{user_id}',
        json.dumps(credentials),
        expire=600
    )

    return HTMLResponse(content="<html><script>window.close();</script></html>")


async def get_hubspot_credentials(user_id: str, org_id: str):
    """Retrieve and remove temporarily stored HubSpot credentials."""
    stored_creds = await get_value_redis(f'hubspot_credentials:{org_id}:{user_id}')
    if not stored_creds:
        raise HTTPException(status_code=400, detail='No credentials found.')

    await delete_key_redis(f'hubspot_credentials:{org_id}:{user_id}')
    return json.loads(stored_creds)


# -------------------------
# Data Processing Functions
# -------------------------
def _create_contact_item(contact: dict) -> IntegrationItem:
    """Convert HubSpot contact data into IntegrationItem format."""
    props = contact.get('properties', {})
    full_name = ' '.join([props.get('firstname') or '', props.get('lastname') or '']).strip()
    display_name = full_name or props.get('email') or 'Unknown Contact'
    return IntegrationItem(
        id=contact.get('id'),
        type='contact',
        name=display_name,
        parent_id=None
    )


async def get_items_hubspot(credentials: str) -> List[dict]:
    """Fetch up to 10 contacts from HubSpot and return as IntegrationItem dicts."""
    try:
        creds = json.loads(credentials)
    except Exception:
        raise HTTPException(status_code=400, detail='Invalid credentials payload.')

    access_token = creds.get('access_token')
    if not access_token:
        raise HTTPException(status_code=400, detail='Missing access token.')

    api_url = 'https://api.hubapi.com/crm/v3/objects/contacts'
    params = {'limit': 10, 'properties': 'firstname,lastname,email'}
    response = requests.get(api_url, headers={'Authorization': f'Bearer {access_token}'}, params=params)

    if response.status_code != 200:
        raise HTTPException(status_code=400, detail=f'Failed to fetch contacts: {response.text}')

    results = response.json().get('results', [])
    return [_create_contact_item(c).__dict__ for c in results]
