#!/usr/bin/env python3

import argparse
import ipaddress
import os
import random
import re
import sys
import time
import uuid

import requests
import yaml

API = os.environ.get("LAB_API_URL", "http://api:8000").rstrip("/")


class Client:
    def __init__(self):
        self.token = None
        self.requests = 0

    def login(self):
        user = os.environ["LAB_USERNAME"]
        password = os.environ["LAB_PASSWORD"]

        r = self.request(
            "POST", "/api/v1/auth/token",
            body={"username": user, "password": password},
            authenticated=False
        )

        self.token = r.json()["token"]
        print(f"Logged in as {user}")

    def request(self, method, path, body=None,
                key=None, authenticated=True):

        safe = (
            method in ("GET", "PUT", "DELETE")
            or key is not None
            or not authenticated
        )

        failures = 0
        renewals = 0
        rate_limits = 0

        while True:
            headers = {}

            if authenticated:
                if self.token is None:
                    self.login()
                headers["Authorization"] = f"Bearer {self.token}"

            if key:
                headers["Idempotency-Key"] = key

            self.requests += 1

            try:
                r = requests.request(
                    method, API + path,
                    json=body, headers=headers, timeout=5
                )

                if r.status_code == 401 and authenticated:
                    renewals += 1
                    if renewals >= 6:
                        r.raise_for_status()
                    print("401: token expired, logging in again")
                    self.login()
                    continue

                if r.status_code == 429:
                    rate_limits += 1
                    if rate_limits >= 60:
                        r.raise_for_status()
                    wait = float(r.headers.get("Retry-After", "1"))
                    print(f"429: waiting {wait}s")
                    time.sleep(wait)
                    continue

                if method == "DELETE" and r.status_code == 404:
                    return r

                if r.status_code != 503 or not safe:
                    r.raise_for_status()
                    return r

                reason = "503"

            except (requests.ConnectionError, requests.Timeout) as e:
                if not safe:
                    raise
                reason = type(e).__name__

            failures += 1

            if failures >= 6:
                raise RuntimeError(f"{method} {path}: retries exhausted")

            wait = 2 ** (failures - 1) + random.uniform(0, 0.5)
            print(f"{reason}: retrying in {wait:.2f}s")
            time.sleep(wait)


def acl_body(entry):
    return {
        "action": entry["action"],
        "src": entry["src"],
        "dst": entry["dst"],
        "protocol": entry.get("protocol", "any"),
        "port": entry.get("port"),
        "description": entry.get("description", "")
    }


def load_intent(filename):
    with open(filename) as f:
        data = yaml.safe_load(f)

    vlans = data["vlans"]
    acl = data["acl"]
    block = ipaddress.ip_network("10.19.0.0/16")

    if len(vlans) < 6:
        raise ValueError("At least 6 VLANs required")

    ids = set()

    for v in vlans:
        vid = v["id"]
        if not 2 <= vid <= 4094 or vid in ids:
            raise ValueError("Invalid or duplicate VLAN ID")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", v["name"]):
            raise ValueError("Invalid VLAN name")
        ids.add(vid)

    if len(acl) < 4:
        raise ValueError("At least 4 ACL entries required")

    actions = {a["action"] for a in acl}

    if actions != {"permit", "deny"}:
        raise ValueError("Permit and deny rules required")

    if not any(a.get("port") is not None for a in acl):
        raise ValueError("At least one port required")

    for a in acl:
        for field in ("src", "dst"):
            if not ipaddress.ip_network(a[field]).subnet_of(block):
                raise ValueError("Address outside assigned block")

        protocol = a.get("protocol", "any")
        port = a.get("port")

        if protocol not in ("any", "tcp", "udp", "icmp"):
            raise ValueError("Invalid protocol")

        if port is not None:
            if protocol not in ("tcp", "udp") or not 1 <= port <= 65535:
                raise ValueError("Invalid port")

    return data


def read_state(client):
    vlans = client.request("GET", "/api/v1/vlans").json()["items"]
    acl = client.request("GET", "/api/v1/acl/entries").json()["items"]
    return vlans, acl


def build_plan(intent, current):
    vlans, acl = current
    desired = {v["id"]: v["name"] for v in intent["vlans"]}
    existing = {v["id"]: v["name"] for v in vlans}
    plan = []

    for vid, name in sorted(desired.items()):
        if existing.get(vid) != name:
            action = "CREATE" if vid not in existing else "RENAME"
            plan.append((
                f"{action} VLAN {vid}: {name}",
                "PUT", f"/api/v1/vlans/{vid}",
                {"id": vid, "name": name}
            ))

    for vid in sorted(existing):
        if vid != 1 and vid not in desired:
            plan.append((
                f"DELETE VLAN {vid}",
                "DELETE", f"/api/v1/vlans/{vid}", None
            ))

    remaining = [acl_body(a) for a in intent["acl"]]

    for entry in acl:
        body = acl_body(entry)

        if body in remaining:
            remaining.remove(body)
        else:
            plan.append((
                f"DELETE ACL {entry['id']}",
                "DELETE",
                f"/api/v1/acl/entries/{entry['id']}", None
            ))

    for body in remaining:
        plan.append((
            f"CREATE ACL {body['description']}",
            "POST", "/api/v1/acl/entries", body
        ))

    return plan


def apply_plan(client, plan):
    for description, method, path, body in plan:
        key = str(uuid.uuid4()) if method == "POST" else None

        print(f"Applying: {description}")
        r = client.request(method, path, body=body, key=key)
        print(f"  HTTP {r.status_code}")


def verify(client, intent):
    remaining = build_plan(intent, read_state(client))

    if remaining:
        print("VERIFICATION FAILED: configuration differs")
        for operation in remaining:
            print("  " + operation[0])
        return False

    print("VERIFIED: API matches intent")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("intent")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    intent = load_intent(args.intent)
    client = Client()

    print("Reading current API state...")
    current = read_state(client)
    plan = build_plan(intent, current)

    print(f"\nPLAN: {len(plan)} changes")

    for operation in plan:
        print("  " + operation[0])

    if not plan:
        print("Empty plan: no changes required")

    if args.dry_run:
        print("DRY RUN: no configuration writes sent")
        return 0

    apply_plan(client, plan)

    success = verify(client, intent)
    print(f"Total HTTP requests: {client.requests}")

    return 0 if success else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
