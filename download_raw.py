"""One-off script: download raw JSON for all Lidl receipts."""

from config import get_refresh_token
from lidl_api.client import LidlClient
from sync import download_all_raw

token = get_refresh_token()
if not token:
    print("No refresh token found. Please log in via the app first.")
    raise SystemExit(1)

client = LidlClient(token)

def progress(current, total):
    print(f"\r  {current}/{total}", end="", flush=True)

print("Downloading raw tickets...")
saved = download_all_raw(client, progress_callback=progress)
print(f"\nDone. Saved {saved} new raw tickets.")
client.close()
