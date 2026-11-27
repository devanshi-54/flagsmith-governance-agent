import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.flagsmith.com/api/v1"
API_KEY = os.getenv("FLAGSMITH_API_KEY")
PROJECT_ID = os.getenv("FLAGSMITH_PROJECT_ID")
NUMERIC_ENV_ID = int(os.getenv("FLAGSMITH_NUMERIC_ENV_ID", "119882"))
FEATURE_ID = int(os.getenv("FLAGSMITH_FEATURE_ID", "303277"))

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

AUDIT_FILE = Path("audit_log.jsonl")

HEADERS = {
    "Authorization": f"Api-Key {API_KEY}",
    "Content-Type": "application/json",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Flagsmith Governance AI Agent")
    parser.add_argument("--error-rate", type=float, default=7.4, help="Current error rate (%%)")
    parser.add_argument("--latency", type=int, default=820, help="Current latency in ms")
    parser.add_argument("--dry-run", action="store_true", help="Preview without changing Flagsmith")
    parser.add_argument(
        "--logs",
        type=int,
        nargs="?",
        const=5,
        default=None,
        metavar="N",
        help="Show last N audit log entries and exit (default: 5)",
    )
    return parser.parse_args()


def get_feature(feature_id: int) -> dict:
    url = f"{BASE_URL}/projects/{PROJECT_ID}/features/{feature_id}/"
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    return res.json()


def get_live_feature_state(env_id: int, feature_id: int) -> dict:
    versions_url = f"{BASE_URL}/environments/{env_id}/features/{feature_id}/versions/"
    v_res = requests.get(versions_url, headers=HEADERS, timeout=15)
    v_res.raise_for_status()
    v_data = v_res.json()
    versions = v_data.get("results", v_data) if isinstance(v_data, dict) else v_data

    live_version = next((v for v in versions if v.get("is_live")), None)
    if not live_version:
        raise RuntimeError("Live version malyu nathi.")

    fs_url = f"{versions_url}{live_version['uuid']}/featurestates/"
    fs_res = requests.get(fs_url, headers=HEADERS, timeout=15)
    fs_res.raise_for_status()
    states = fs_res.json()
    if not states:
        raise RuntimeError("Live version ma feature state malyu nathi.")
    return states[0]


def set_feature_enabled_v2(env_id: int, feature_id: int, target_enabled: bool) -> dict:
    versions_url = f"{BASE_URL}/environments/{env_id}/features/{feature_id}/versions/"

    create_res = requests.post(versions_url, headers=HEADERS, json={}, timeout=15)
    create_res.raise_for_status()
    draft_uuid = create_res.json()["uuid"]

    fs_url = f"{versions_url}{draft_uuid}/featurestates/"
    fs_res = requests.get(fs_url, headers=HEADERS, timeout=15)
    fs_res.raise_for_status()
    draft_states = fs_res.json()
    if not draft_states:
        raise RuntimeError("Draft version ma feature state malyu nathi.")
    fs_id = draft_states[0]["id"]

    patch_res = requests.patch(
        f"{fs_url}{fs_id}/",
        headers=HEADERS,
        json={"enabled": target_enabled},
        timeout=15,
    )
    patch_res.raise_for_status()

    pub_res = requests.post(
        f"{versions_url}{draft_uuid}/publish/",
        headers=HEADERS,
        json={},
        timeout=15,
    )
    pub_res.raise_for_status()
    return {"draft_uuid": draft_uuid, "published": pub_res.json()}


def compute_risk_score(metrics: dict) -> dict:
    error_rate = metrics["error_rate"]
    latency_ms = metrics["latency_ms"]
    history = metrics["recent_error_rates"]

    error_pts = min(60.0, (error_rate / 10.0) * 60.0)
    latency_pts = min(25.0, ((latency_ms - 400) / 800.0) * 25.0) if latency_ms > 400 else 0.0

    trend_pts = 0.0
    if len(history) >= 2:
        prev_avg = sum(history[:-1]) / len(history[:-1])
        diff = history[-1] - prev_avg
        if diff > 0:
            trend_pts = min(15.0, (diff / 5.0) * 15.0)

    score = round(min(100.0, error_pts + latency_pts + trend_pts), 1)
    return {
        "risk_score": score,
        "breakdown": {
            "error_pts": round(error_pts, 1),
            "latency_pts": round(latency_pts, 1),
            "trend_pts": round(trend_pts, 1),
        },
    }


def decide_action(current_enabled: bool, risk_score: float, error_rate: float) -> dict:
    if risk_score >= 60.0 and current_enabled:
        return {
            "action": "disable_flag",
            "target_enabled": False,
            "reason": f"High risk score ({risk_score}/100) with error rate {error_rate}% while flag is ON.",
        }
    if risk_score < 35.0 and not current_enabled:
        return {
            "action": "enable_flag",
            "target_enabled": True,
            "reason": f"Low risk score ({risk_score}/100) and error rate {error_rate}% is healthy while flag is OFF.",
        }
    return {
        "action": "no_change",
        "target_enabled": current_enabled,
        "reason": f"Risk score is {risk_score}/100; no flag toggle needed right now.",
    }


def generate_ai_note(context_payload: dict) -> str:
    prompt = (
        "You are a concise SRE assistant. Given this feature-flag telemetry and proposal JSON, "
        "write 2 short practical sentences explaining what's happening and what to watch out for.\n"
        f"{json.dumps(context_payload)}"
    )

    if GROQ_API_KEY:
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "llama-3.1-8b-instant",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                },
                timeout=12,
            )
            if r.ok:
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    if GEMINI_API_KEY:
        try:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
            )
            r = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=12,
            )
            if r.ok:
                candidates = r.json().get("candidates", [])
                if candidates:
                    return candidates[0]["content"]["parts"][0]["text"].strip()
        except Exception:
            pass

    return (
        f"Risk breakdown -> error: {context_payload['breakdown']['error_pts']}, "
        f"latency: {context_payload['breakdown']['latency_pts']}, "
        f"trend: {context_payload['breakdown']['trend_pts']}."
    )


def append_audit_log(entry: dict) -> None:
    with AUDIT_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def print_recent_logs(limit: int = 5) -> None:
    if not AUDIT_FILE.exists():
        print("Haju sudhi koi audit log malyo nathi.")
        return

    lines = AUDIT_FILE.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        print("Audit log file khali che.")
        return

    recent = [json.loads(line) for line in lines[-limit:]]
    print(f"\n=== Last {len(recent)} Audit Log Entries ===")
    for item in recent:
        ts = item.get("timestamp_utc", "")[:19].replace("T", " ")
        err = item.get("metrics", {}).get("error_rate")
        lat = item.get("metrics", {}).get("latency_ms")
        risk = item.get("risk_score")
        prop = item.get("proposal")
        appr = item.get("approval")
        print(f"[{ts} UTC] err={err}% | lat={lat}ms | risk={risk} | {prop} | {appr}")


def main() -> None:
    args = parse_args()
    if args.logs is not None:
        print_recent_logs(args.logs)
        return

    if not API_KEY or not PROJECT_ID:
        print("Error: .env ma FLAGSMITH_API_KEY ane FLAGSMITH_PROJECT_ID check kar.")
        return

    metrics = {
        "error_rate": args.error_rate,
        "latency_ms": args.latency,
        "recent_error_rates": [1.5, 3.2, args.error_rate],
    }

    feature = get_feature(FEATURE_ID)
    live_state = get_live_feature_state(NUMERIC_ENV_ID, FEATURE_ID)
    current_enabled = bool(live_state.get("enabled"))

    risk_info = compute_risk_score(metrics)
    risk_score = risk_info["risk_score"]
    proposal = decide_action(current_enabled, risk_score, metrics["error_rate"])

    ai_note = generate_ai_note(
        {
            "feature": feature.get("name"),
            "current_enabled": current_enabled,
            "metrics": metrics,
            "risk_score": risk_score,
            "breakdown": risk_info["breakdown"],
            "proposal": proposal["action"],
        }
    )

    print("\n=== Flagsmith Governance Agent ===")
    print(f"Feature       : {feature.get('name')} (ID: {FEATURE_ID})")
    print(f"Current State : {'ON' if current_enabled else 'OFF'}")
    print(
        f"Metrics       : error_rate={metrics['error_rate']}%, "
        f"latency={metrics['latency_ms']}ms, history={metrics['recent_error_rates']}"
    )
    print(f"Risk Score    : {risk_score}/100 {risk_info['breakdown']}")
    print(f"Proposal      : {proposal['action']} -> {proposal['reason']}")
    print(f"AI Note       : {ai_note}")

    approval_status = "not_needed"
    publish_result = None

    if proposal["action"] == "no_change":
        print("Koi change jaruri nathi.")
    elif args.dry_run:
        approval_status = "dry_run"
        print("Dry-run mode: Flagsmith ma koi change karyo nathi.")
    else:
        choice = input("\nApprove karvu che? (y/n): ").strip().lower()
        if choice == "y":
            approval_status = "approved"
            publish_result = set_feature_enabled_v2(
                NUMERIC_ENV_ID, FEATURE_ID, proposal["target_enabled"]
            )
            new_label = "ON" if proposal["target_enabled"] else "OFF"
            print(f"Done! '{feature.get('name')}' live Development ma {new_label} thay gayu che.")
        else:
            approval_status = "rejected"
            print("Rejected by human. Flagsmith ma koi change karyo nathi.")

    append_audit_log(
        {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "feature_id": FEATURE_ID,
            "feature_name": feature.get("name"),
            "previous_enabled": current_enabled,
            "metrics": metrics,
            "risk_score": risk_score,
            "proposal": proposal["action"],
            "approval": approval_status,
            "publish_result": publish_result,
        }
    )
    print(f"Audit log updated -> {AUDIT_FILE.resolve()}")


if __name__ == "__main__":
    main()