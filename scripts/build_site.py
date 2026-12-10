#!/usr/bin/env python3
"""Fail-closed GitHub Pages builder: never publish an unreleased ZIP."""
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo("Asia/Kolkata")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,71}$")
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def due(value, now):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", value):
        return False
    try:
        return now >= dt.datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
    except ValueError:
        return False

def open_batches(root, temp):
    # Fail closed: without the private repository secret, do not decrypt or
    # expose the 50 future approved resources from this encrypted archive.
    if not os.getenv("DP_VAULT_PASSPHRASE", ""):
        return []
    archive_paths = sorted((root / "vault").glob("*.zip.enc"))
    chunk_dir = root / "vault" / "chunks"
    if (chunk_dir / "manifest.json").exists():
        manifest = load(chunk_dir / "manifest.json")
        count = manifest["chunks"]
        size = manifest["encrypted_file_bytes"]
        digest = manifest["encrypted_file_sha256"]
        chunk_bytes = manifest["chunk_bytes"]
        if count != 44 or size != 11504144 or chunk_bytes != 262144:
            raise ValueError("Unexpected sealed video vault chunk metadata")
        if archive_paths:
            raise ValueError("Encrypted archive staged twice, refusing duplicate packs")
        assembled = temp / "sealed-batch-001.zip.enc"
        h = hashlib.sha256()
        length = 0
        with assembled.open("wb") as out:
            for i in range(1, count + 1):
                source = chunk_dir / ("encpart-%03d.bin" % i)
                chunk = source.read_bytes()
                expected = min(chunk_bytes, size - (i - 1) * chunk_bytes)
                if len(chunk) != expected:
                    raise ValueError("Encrypted chunk missing or incomplete: %03d" % i)
                h.update(chunk)
                length += len(chunk)
                out.write(chunk)
        if length != size or h.hexdigest() != digest:
            raise ValueError("Sealed encrypted archive SHA-256 mismatch")
        archive_paths.append(assembled)
    archives = []
    for i, path in enumerate(archive_paths):
        output = temp / ("batch-%04d.zip" % i)
        proc = subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
             "-in", str(path), "-out", str(output), "-pass", "env:DP_VAULT_PASSPHRASE"],
            env=os.environ, capture_output=True
        )
        if proc.returncode:
            raise RuntimeError("Encrypted video vault decryption failed; verify private key")
        archives.append(zipfile.ZipFile(output))
    return archives

def find_zip(archives, video_id):
    matches = []
    for archive in archives:
        for member in archive.namelist():
            name = member.replace("\\", "/")
            if name == video_id + ".zip" or name.endswith("/" + video_id + ".zip"):
                matches.append((archive, member))
    if len(matches) > 1:
        raise ValueError("Duplicate resource pack: " + video_id)
    return matches[0] if matches else None

def build(root=ROOT, output=None, now=None, public_ids=None):
    root = Path(root)
    output = Path(output) if output else root / "_site"
    site = load(root / "config/site.json")
    plan = load(root / "config/videos.json")["videos"]
    base = site["base_url"].rstrip("/") + "/"
    if not base.startswith("https://"):
        raise ValueError("Site URL must use HTTPS.")
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(root / "site", output)
    (output / "resources").mkdir(exist_ok=True)
    now = now or dt.datetime.now(IST)
    ids = set()
    proof_file = root / "config/discovered.json"
    proof_registry = load(proof_file).get("shorts", {}) if proof_file.exists() else {}
    due_videos = []
    for v in plan:
        vid = v.get("id", "")
        if not ID.fullmatch(vid) or vid in ids:
            raise ValueError("Invalid/duplicate ID: " + repr(vid))
        ids.add(vid)
        # Shorts use a durable GitHub Actions discovery ledger, populated from
        # the public channel RSS and verified Shorts tab / unique title evidence.
        # Do not assume a video went live merely because 11 AM has passed.
        proof = proof_registry.get(vid, {})
        youtube_id = proof.get("youtube_id", "") if v.get("type") == "short" else ""
        if (v.get("approved") is True and due(v.get("release_at_ist"), now)
                and YOUTUBE_ID.fullmatch(youtube_id)
                and (proof.get("proof", "").startswith("public-channel-feed")
                     or proof.get("proof", "") == "verified-shorts-page-channel-and-timestamp")):
            due_videos.append({**v, "youtube_id": youtube_id})
    if not site.get("privacy_contact_email") or "@" not in site["privacy_contact_email"]:
        print("Privacy contact missing; holding all releases.", file=sys.stderr)
        due_videos = []
    if public_ids is None:
        public_ids = {v["youtube_id"] for v in due_videos}
    ready = [v for v in due_videos if v["youtube_id"] in public_ids]
    published = []
    with tempfile.TemporaryDirectory() as temp:
        archives = open_batches(root, Path(temp)) if ready else []
        for v in ready:
            match = find_zip(archives, v["id"])
            if match:
                archive, member = match
                blob = archive.read(member)
            else:
                # An already released pack may be staged independently when the
                # encrypted all-video vault has not been connected. Git history
                # must never contain a future or unverified plaintext pack.
                released = root / "released_source" / (v["id"] + ".zip")
                if not released.is_file():
                    print("Encrypted resource pack missing; holding", v["id"], file=sys.stderr)
                    continue
                blob = released.read_bytes()
            if hashlib.sha256(blob).hexdigest().lower() != v["sha256"].lower():
                raise ValueError("Resource SHA mismatch: " + v["id"])
            if not zipfile.is_zipfile(io.BytesIO(blob)):
                raise ValueError("Invalid ZIP: " + v["id"])
            (output / "resources" / (v["id"] + ".zip")).write_bytes(blob)
            # Cover assets are copied only after the resource passes release checks.
            cover_dir = output / "covers"
            cover_dir.mkdir(exist_ok=True)
            cover = root / "cover_source" / (v["id"] + ".svg")
            target = cover_dir / (v["id"] + ".svg")
            if cover.is_file():
                shutil.copyfile(cover, target)
            else:
                from html import escape
                import textwrap
                lines = textwrap.wrap(v["title"], width=19, break_long_words=True)[:4]
                labels = "".join('<text x="55" y="%s" font-size="38" font-weight="bold" fill="white">%s</text>' % (145 + i * 45, escape(line)) for i, line in enumerate(lines))
                target.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 400" font-family="Arial,sans-serif"><rect width="800" height="400" fill="#102a43"/><circle cx="730" cy="60" r="230" fill="#24587c"/><text x="55" y="105" fill="#f4c64e" font-size="22" font-weight="bold">DIGITAL PATHSHALA</text>' + labels + '<rect x="600" y="145" width="130" height="130" rx="24" fill="#f4c64e"/><path d="M640 175 L700 210 L640 245 Z" fill="#102a43"/><text x="55" y="365" fill="#f4c64e" font-size="20">FREE LEARNING RESOURCE PACK</text></svg>', encoding="utf-8")
            versioned_cover = cover_dir / (v["id"] + "-" + hashlib.sha256(target.read_bytes()).hexdigest()[:12] + ".svg")
            shutil.copyfile(target, versioned_cover)
            published.append({
                "cover_url": "covers/" + v["id"] + "-" + hashlib.sha256(target.read_bytes()).hexdigest()[:12] + ".svg",
                "id": v["id"], "title": v["title"], "type": v["type"],
                "description": v.get("description", ""),
                "release_at_ist": v["release_at_ist"], "status": "live",
                "youtube_url": "https://www.youtube.com/watch?v=" + v["youtube_id"],
                "resource_url": base + "resources/" + v["id"] + ".zip",
                "resources": v.get("resources", [])
            })
        for archive in archives:
            archive.close()
    published.sort(key=lambda v: (v["release_at_ist"], v["id"]), reverse=True)
    (output / "videos.json").write_text(json.dumps({"videos": published}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Generate independent resources from the separately approved catalogue.
    # Existing video URLs, dates and ZIP release logic are unchanged.
    import importlib.util
    spec = importlib.util.spec_from_file_location("independent_builder", Path(__file__).with_name("build_independent.py"))
    independent_builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(independent_builder)
    independent_items = independent_builder.publish(root, output, now, base)
    seo_spec = importlib.util.spec_from_file_location("build_seo", Path(__file__).with_name("build_seo.py"))
    build_seo = importlib.util.module_from_spec(seo_spec)
    seo_spec.loader.exec_module(build_seo)
    build_seo.publish(output, base, published, independent_items)
    (output / ".nojekyll").touch()
    print("Published resource count:", len(published), "out of", len(plan), "prepared video IDs.")
    return published

if __name__ == "__main__":
    build()
