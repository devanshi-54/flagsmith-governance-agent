import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("FLAGSMITH_API_KEY")
BASE_URL = "https://api.flagsmith.com/api/v1"
HEADERS = {
    "Authorization": f"Api-Key {API_KEY}",
    "Content-Type": "application/json",
}

numeric_env_id = 119882
feature_id = 303277
versions_url = f"{BASE_URL}/environments/{numeric_env_id}/features/{feature_id}/versions/"

# 1. Create a new version (draft)
r_create = requests.post(versions_url, headers=HEADERS, json={}, timeout=15)
print("Create version:", r_create.status_code, r_create.text[:400])

if r_create.ok:
    draft = r_create.json()
    draft_uuid = draft.get("uuid")

    # 2. Get feature states in draft version
    fs_url = f"{versions_url}{draft_uuid}/featurestates/"
    r_fs = requests.get(fs_url, headers=HEADERS, timeout=15)
    print("Draft featurestates:", r_fs.status_code, r_fs.text[:400])

    if r_fs.ok and r_fs.json():
        fs_item = r_fs.json()[0]
        fs_id = fs_item.get("id")

        # 3. Toggle enabled -> False in draft version
        r_patch = requests.patch(
            f"{fs_url}{fs_id}/",
            headers=HEADERS,
            json={"enabled": False},
            timeout=15,
        )
        print("Patch draft featurestate:", r_patch.status_code, r_patch.text[:400])

        # 4. Publish draft version
        r_pub = requests.post(
            f"{versions_url}{draft_uuid}/publish/",
            headers=HEADERS,
            json={},
            timeout=15,
        )
        print("Publish version:", r_pub.status_code, r_pub.text[:400])