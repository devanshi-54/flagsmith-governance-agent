import os
import requests
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("FLAGSMITH_API_KEY")
project_id = os.getenv("FLAGSMITH_PROJECT_ID")

if not api_key or not project_id:
    print("Error: .env ma FLAGSMITH_API_KEY athva FLAGSMITH_PROJECT_ID missing che.")
    raise SystemExit(1)

url = f"https://api.flagsmith.com/api/v1/projects/{project_id}/features/"
headers = {
    "Authorization": f"Api-Key {api_key}",
    "Content-Type": "application/json",
}

response = requests.get(url, headers=headers, timeout=15)
print("Status Code:", response.status_code)

if response.ok:
    data = response.json()
    features = data.get("results", data) if isinstance(data, dict) else data
    print("Features count:", len(features))
    for item in features:
        if isinstance(item, dict):
            print("-", item.get("name"), "| id:", item.get("id"))
        else:
            print("-", item)
else:
    print("Response:", response.text)