"""Gets a TickTick access token (OAuth) and saves it in .env."""
import getpass
import secrets
import webbrowser
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from .config import save_env
from .ticktick import BASE_URL

AUTHORIZE_URL = "https://ticktick.com/oauth/authorize"
TOKEN_URL = "https://ticktick.com/oauth/token"
REDIRECT_URI = "http://localhost:8080"
SCOPE = "tasks:read tasks:write"


def code_from(address, state):
    """Reads the code from the address TickTick redirected to."""
    query = parse_qs(urlparse(address.strip()).query)
    if query.get("state") != [state]:
        raise SystemExit("That address is not from this authorization attempt; run the command again")
    if not query.get("code"):
        raise SystemExit("No authorization code in that address")
    return query["code"][0]


def authorize(client_id, client_secret):
    if not client_id or not client_secret:
        raise SystemExit("Set TICKTICK_CLIENT_ID and TICKTICK_CLIENT_SECRET in .env first")
    state = secrets.token_urlsafe(16)
    url = AUTHORIZE_URL + "?" + urlencode({"client_id": client_id, "scope": SCOPE, "state": state,
                                           "redirect_uri": REDIRECT_URI, "response_type": "code"})
    print("Approve access in your browser. If it did not open, visit:\n" + url)
    webbrowser.open(url)
    print("\nYou will land on a localhost page that does not load. Copy its full address.")
    code = code_from(getpass.getpass("Paste it here (hidden), then press Enter: "), state)
    resp = requests.post(TOKEN_URL, auth=(client_id, client_secret), timeout=15, data={
        "code": code, "grant_type": "authorization_code", "scope": SCOPE, "redirect_uri": REDIRECT_URI})
    resp.raise_for_status()
    token = resp.json()["access_token"]
    save_env("TICKTICK_ACCESS_TOKEN", token)
    print("Saved TICKTICK_ACCESS_TOKEN in .env")
    print_lists(token)


def print_lists(token):
    if not token:
        raise SystemExit("TICKTICK_ACCESS_TOKEN is not set in .env")
    resp = requests.get(BASE_URL + "/project", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    resp.raise_for_status()
    lists = resp.json()
    print("\nYour lists (ID, name):" if lists else "\nNo lists yet. Create one in TickTick and run ticktick-lists.")
    for item in lists:
        print(f"{item['id']}  {item['name']}")
