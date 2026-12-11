#!/usr/bin/env python3
"""Reserve a patch-release tag for a main build, or resolve a manual build."""

import json
import os
import re
import subprocess
from pathlib import Path


STABLE_TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")
VERSION = re.compile(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?(?:-[A-Za-z0-9.]+)?")


def gh(*args):
    return subprocess.check_output(["gh", "api", *args], text=True, stderr=subprocess.PIPE)


def reserve_tag(repository, sha):
    for _ in range(10):
        pages = json.loads(gh("--paginate", "--slurp", f"repos/{repository}/tags?per_page=100"))
        stable = []
        for page in pages:
            for tag in page:
                match = STABLE_TAG.fullmatch(tag["name"])
                if match:
                    stable.append((tuple(map(int, match.groups())), tag))
        # A rerun must rebuild the same version, including after a failed build.
        existing = [item for item in stable if item[1]["commit"]["sha"] == sha]
        if existing:
            return max(existing, key=lambda item: item[0])[1]["name"]
        major, minor, patch = max((item[0] for item in stable), default=(1, 0, 0))
        tag = f"v{major}.{minor}.{patch + 1}"
        try:
            gh("--method", "POST", f"repos/{repository}/git/refs",
               "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")
            return tag
        except subprocess.CalledProcessError as error:
            # Another merge can reserve this version between listing and creating.
            # Ref creation is atomic; relist rather than overwrite an existing tag.
            if "HTTP 422" not in error.stderr:
                raise
    raise RuntimeError("Could not reserve a release tag after 10 attempts")


def main():
    build = subprocess.check_output(["git", "rev-list", "--count", "HEAD"], text=True).strip()
    if not build.isdigit() or int(build) < 1:
        raise RuntimeError("Could not determine the build number")
    if os.environ["GITHUB_EVENT_NAME"] == "push":
        if os.environ["GITHUB_REF"] != "refs/heads/main":
            raise RuntimeError("Automatic releases must run on main")
        tag = reserve_tag(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"])
        version = tag[1:]
    else:
        version = os.environ["MANUAL_VERSION"]
        tag = ""
    if not VERSION.fullmatch(version):
        raise ValueError(f"Invalid version: {version!r}")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.write(f"version={version}\nbuild={build}\ntag={tag}\n")
    print(f"Version {version}, build {build}" + (f", tag {tag}" if tag else " (artifact only)"))


if __name__ == "__main__":
    main()
