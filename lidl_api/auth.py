"""
Lidl Plus OAuth authentication via Selenium.

Opens a browser window for the user to log in manually on the Lidl website.
After successful login, intercepts the OAuth redirect to get the refresh token.
Only needed for the first login — after that, the refresh token is used directly.
"""

import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.parse

import requests
from selenium import webdriver
from selenium.common.exceptions import WebDriverException

logger = logging.getLogger(__name__)

AUTH_BASE = "https://accounts.lidl.com"
TOKEN_URL = f"{AUTH_BASE}/connect/token"
CLIENT_ID = "LidlPlusNativeClient"
CLIENT_SECRET = "secret"
BASIC_AUTH = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
REDIRECT_URI = "com.lidlplus.app://callback"
SCOPES = "openid profile offline_access lpprofile lpapis"

LOGIN_TIMEOUT = 300  # 5 minutes for user to complete login


class AuthError(Exception):
    pass


class BrowserNotFoundError(AuthError):
    pass


def _generate_pkce() -> tuple[str, str]:
    """Generate PKCE code_verifier and code_challenge."""
    verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _build_auth_url(code_challenge: str, state: str) -> str:
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{AUTH_BASE}/connect/authorize?{urllib.parse.urlencode(params)}"


def _get_driver() -> webdriver.Chrome | webdriver.Edge:
    """Try to get a working Selenium WebDriver (Chrome or Edge)."""
    # Try Chrome first, with performance logging enabled to catch redirects
    try:
        opts = webdriver.ChromeOptions()
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.set_capability("goog:loggingPrefs", {"performance": "ALL"})
        return webdriver.Chrome(options=opts)
    except Exception as e:
        logger.debug("Chrome not available: %s", e)

    # Try Edge
    try:
        opts = webdriver.EdgeOptions()
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.set_capability("ms:loggingPrefs", {"performance": "ALL"})
        return webdriver.Edge(options=opts)
    except Exception as e:
        logger.debug("Edge not available: %s", e)

    raise BrowserNotFoundError("No supported browser found (Chrome or Edge required)")


def _extract_code_from_url(url: str) -> str | None:
    """Try to extract OAuth code from a redirect URL."""
    if not url or not url.startswith(REDIRECT_URI):
        return None
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    if "code" not in params:
        # Some OAuth flows put params after the fragment
        params = urllib.parse.parse_qs(parsed.fragment)
    if "code" in params:
        return params["code"][0]
    return None


def _check_performance_logs(driver) -> str | None:
    """Scan browser performance logs for the redirect URL containing the auth code."""
    try:
        logs = driver.get_log("performance")
    except Exception:
        return None

    for entry in logs:
        try:
            msg = json.loads(entry["message"])["message"]
            # Look for network request to our redirect URI
            if msg.get("method") in (
                "Network.requestWillBeSent",
                "Network.responseReceived",
                "Page.frameScheduledNavigation",
                "Page.frameRequestedNavigation",
            ):
                url = ""
                params = msg.get("params", {})
                if "request" in params:
                    url = params["request"].get("url", "")
                elif "url" in params:
                    url = params["url"]
                elif "response" in params:
                    url = params["response"].get("url", "")

                code = _extract_code_from_url(url)
                if code:
                    return code
        except (json.JSONDecodeError, KeyError, TypeError):
            continue

    return None


def _exchange_code(code: str, code_verifier: str) -> dict:
    """Exchange authorization code for tokens."""
    payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": code_verifier,
    }
    headers = {
        "Authorization": f"Basic {BASIC_AUTH}",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    resp = requests.post(TOKEN_URL, data=payload, headers=headers, timeout=15)

    if resp.status_code != 200:
        # Log full error response for debugging
        logger.error("Token exchange failed: %s %s", resp.status_code, resp.text)
        raise AuthError(f"Token exchange failed ({resp.status_code}): {resp.text[:300]}")

    return resp.json()


def login() -> str:
    """
    Open browser for user to log in to Lidl Plus.

    The user completes login manually in the browser. We detect the OAuth
    redirect and exchange the code for a refresh token.

    Returns:
        refresh_token string

    Raises:
        AuthError on any failure
        BrowserNotFoundError if no suitable browser found
    """
    code_verifier, code_challenge = _generate_pkce()
    state = secrets.token_urlsafe(32)
    auth_url = _build_auth_url(code_challenge, state)

    logger.info("Opening browser for Lidl Plus login...")
    driver = _get_driver()

    try:
        driver.get(auth_url)
        logger.info("Waiting for user to complete login (timeout: %ds)...", LOGIN_TIMEOUT)

        code = None
        start = time.time()

        while time.time() - start < LOGIN_TIMEOUT:
            # Method 1: Check current URL (works if browser shows redirect URL)
            try:
                current_url = driver.current_url
                code = _extract_code_from_url(current_url)
                if code:
                    logger.info("Got auth code from URL redirect")
                    break
            except WebDriverException:
                # Browser might have been closed by the user
                raise AuthError("Browser was closed before login completed")

            # Method 2: Check performance logs (catches redirect even if URL bar doesn't update)
            code = _check_performance_logs(driver)
            if code:
                logger.info("Got auth code from performance logs")
                break

            time.sleep(0.5)
        else:
            raise AuthError("Login timed out. Please try again.")

    finally:
        try:
            driver.quit()
        except Exception:
            pass

    # Exchange code for tokens
    logger.info("Exchanging auth code for tokens...")
    try:
        tokens = _exchange_code(code, code_verifier)
    except requests.HTTPError as e:
        raise AuthError(f"Token exchange failed: {e}")

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise AuthError("No refresh token in response")

    logger.info("Login successful!")
    return refresh_token
