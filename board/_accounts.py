"""Make the made-up Google accounts in the sign-in emulator: the people on the local list, and one who is not on it."""
import json
import os
import urllib.request
from pathlib import Path

HOST = os.environ["FIREBASE_AUTH_EMULATOR_HOST"]
SECONDS = 5


def sign_in(email: str, name: str, verified: bool = True) -> str:
    """Sign in as a made-up Google account, and give back its token."""
    google = json.dumps({"sub": email, "email": email, "email_verified": verified, "name": name})
    body = {"postBody": f"id_token={google}&providerId=google.com", "requestUri": "http://localhost", "returnSecureToken": True, "returnIdpCredential": True}
    request = urllib.request.Request(
        f"http://{HOST}/identitytoolkit.googleapis.com/v1/accounts:signInWithIdp?key=local",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=SECONDS) as answer:
        return str(json.load(answer)["idToken"])


if __name__ == "__main__":
    for person in json.loads(Path(os.environ["CHECKLIST_PEOPLE"]).read_text(encoding="utf-8")):
        sign_in(person["email"], person["name"])
    sign_in("stranger@example.com", "Test Stranger")
