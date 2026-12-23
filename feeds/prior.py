"""Workflow prior-file gate. Only a verified 404 chain or a named manual reset starts empty."""
import argparse
import os
from pathlib import Path
import subprocess

import snapshot as s

WITNESSES = {
    "gdelt-state.json": ("history.json", "tension.json"),
    "history.json": ("pulse.json", "tension.json"),
}


def prepare(folder, primary, event, reset, read):
    s.require(primary in WITNESSES, "Unknown prior")
    target = folder / primary
    s.require(not target.exists(), "Expected an empty staging location")
    if reset != "none":
        s.require(event == "workflow_dispatch" and reset == primary, "Invalid reset")
        return
    status, raw = read(primary)
    if status == 200:
        # Each collector checks the schema, digest and time before using its prior.
        s.atomic(target, raw)
        return
    s.require(status == 404, "Cannot read "+primary)
    for witness in WITNESSES[primary]:
        code, _ = read(witness)
        s.require(code == 404, "Missing "+primary+" with existing or unreadable "+witness)


def download(name):
    run = os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    url = "https://arok.ai/feeds/"+name+"?run="+run
    response = subprocess.run(["curl", "--silent", "--show-error", "--proto", "=https",
                               "--max-time", "45", "--write-out", "%{http_code}", url],
                              check=True, stdout=subprocess.PIPE).stdout
    return int(response[-3:]), response[:-3]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("primary", choices=WITNESSES)
    args = parser.parse_args()
    prepare(args.folder, args.primary, os.environ["GITHUB_EVENT_NAME"],
            os.environ.get("RESET") or "none", download)
