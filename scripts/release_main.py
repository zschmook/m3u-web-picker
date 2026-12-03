"""Reserve one numbered release per main commit; retries reuse its tag."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class GitHub:
    def __init__(self, repository: str, token: str):
        self.repository = repository
        self.token = token

    def request(self, path: str, data=None, method=None):
        request = Request(f"https://api.github.com/repos/{self.repository}/{path}",
            data=None if data is None else json.dumps(data).encode(), method=method,
            headers={"Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json", "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "M3U-Web-Picker-Release"})
        with urlopen(request, timeout=60) as response:
            return None if response.status == 204 else json.load(response)

    def upload_asset(self, release_id: int, name: str, payload: bytes):
        request = Request(
            f"https://uploads.github.com/repos/{self.repository}/releases/{release_id}/assets?{urlencode({'name': name})}",
            data=payload, method="POST", headers={"Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json", "Content-Type": "application/octet-stream",
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "M3U-Web-Picker-Release"})
        with urlopen(request, timeout=60) as response:
            return json.load(response)


def numbered_tags(refs):
    return [((int(match[1]), int(match[2] or 0)), ref) for ref in refs
            if (match := re.fullmatch(r"refs/tags/v(\d+)(?:\.(\d+))?", ref["ref"]))]


def reserve_tag(api, sha):
    for _ in range(20):
        tags = numbered_tags(api.request("git/matching-refs/tags/v"))
        for _, ref in sorted(tags, reverse=True, key=lambda item: item[0]):
            target = ref["object"]
            while target["type"] == "tag":
                target = api.request(f"git/tags/{target['sha']}")["object"]
            if target["sha"] == sha:
                return ref["ref"].removeprefix("refs/tags/")
        tag = f"v{max((version[0] for version, _ in tags), default=31) + 1}"
        try:
            api.request("git/refs", {"ref": f"refs/tags/{tag}", "sha": sha})
            return tag
        except HTTPError as error:
            # Another main push can reserve this number concurrently. Verify
            # that collision before retrying; other validation errors must fail.
            if error.code != 422:
                raise
            try:
                api.request(f"git/ref/tags/{tag}")
            except HTTPError:
                raise error
    raise RuntimeError("Could not reserve a release number after concurrent pushes.")


def find_release(api, tag):
    try:
        return api.request(f"releases/tags/{tag}")
    except HTTPError as error:
        if error.code != 404:
            raise
    # The release-by-tag endpoint excludes drafts. The authenticated list
    # includes them, so failed runs can find and resume their draft release.
    page = 1
    while True:
        releases = api.request(f"releases?per_page=100&page={page}")
        for release in releases:
            if release["tag_name"] == tag:
                return release
        if len(releases) < 100:
            return None
        page += 1


def prepare(api, sha):
    tag = reserve_tag(api, sha)
    if find_release(api, tag) is None:
        payload = {"tag_name": tag, "target_commitish": sha,
            "name": tag, "draft": True, "generate_release_notes": True}
        notes = Path(__file__).resolve().parents[1] / "docs" / "releases" / f"{tag}.md"
        if notes.is_file():
            payload["body"] = notes.read_text(encoding="utf-8")
        api.request("releases", payload)
    return tag


def upload_assets(api, tag, sha, root=None):
    if api.request(f"git/ref/tags/{tag}")["object"]["sha"] != sha:
        raise RuntimeError("Release tag does not match the workflow commit.")
    release = find_release(api, tag)
    if release is None:
        raise RuntimeError("The reserved release was not found.")
    root = Path(root) if root is not None else Path(__file__).resolve().parents[1]
    files = {"docker-compose.release.yml": "docker-compose.release.yml",
        "docker-compose.gpu.yml": "docker-compose.gpu.yml",
        "compose/docker-compose.discovery.yml": "docker-compose.discovery.yml",
        ".env.example": "default.env.example"}
    # Read all files before modifying the release; retry skips identical uploads.
    payloads = [(name, (root / source).read_bytes()) for source, name in files.items()]
    assets = {asset["name"]: asset for asset in release.get("assets", [])}
    for name, payload in payloads:
        existing = assets.get(name)
        digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        if existing and existing.get("state") == "uploaded" and existing.get("digest") == digest:
            continue
        if existing:
            api.request(f"releases/assets/{existing['id']}", method="DELETE")
        api.upload_asset(release["id"], name, payload)


def publish(api, tag, sha):
    ref = api.request(f"git/ref/tags/{tag}")
    if ref["object"]["sha"] != sha:
        raise RuntimeError("Release tag does not match the workflow commit.")
    release = find_release(api, tag)
    if release is None:
        raise RuntimeError("The reserved release was not found.")
    current = api.request("branches/main")["commit"]["sha"] == sha
    api.request(f"releases/{release['id']}", {"tag_name": tag, "target_commitish": sha, "draft": False,
        "make_latest": "true" if current else "false"}, method="PATCH")


def verify_public_image(image, tag):
    if not image.startswith("ghcr.io/"):
        raise ValueError("Expected a GitHub Container Registry image.")
    name = image.removeprefix("ghcr.io/")
    query = urlencode({"service": "ghcr.io", "scope": f"repository:{name}:pull"})
    # This token is anonymous, never the authenticated workflow credential.
    with urlopen(f"https://ghcr.io/token?{query}", timeout=30) as response:
        token = json.load(response)["token"]
    request = Request(f"https://ghcr.io/v2/{name}/manifests/{tag}", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json"})
    with urlopen(request, timeout=30) as response:
        manifest = json.load(response)
    platforms = {(item.get("platform", {}).get("os"), item.get("platform", {}).get("architecture"))
                 for item in manifest.get("manifests", [])}
    if not {("linux", "amd64"), ("linux", "arm64")} <= platforms:
        raise RuntimeError("The public image is missing a supported architecture.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("prepare", "upload", "publish", "verify"))
    args = parser.parse_args()
    if args.command == "verify":
        verify_public_image(os.environ["IMAGE"], os.environ["TAG"])
        return
    api = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])
    sha = os.environ["GITHUB_SHA"]
    if args.command == "prepare":
        tag = prepare(api, sha)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            output.write(f"tag={tag}\nimage=ghcr.io/{api.repository.lower()}\n")
        print(f"Reserved {tag} for {sha[:12]}")
    elif args.command == "upload":
        upload_assets(api, os.environ["RELEASE_TAG"], sha)
    else:
        publish(api, os.environ["RELEASE_TAG"], sha)


if __name__ == "__main__":
    main()
