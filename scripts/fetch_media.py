"""
fetch_media.py — Extract tweet images for hero treatment
========================================================

For each bookmark, fetches the first image URL from the tweet's media entities.
Saves to xai/raw/assets/<tweet_id>.<ext> for use in the Atlantic layout.

Usage:
    python3 fetch_media.py --in scored.json --out-dir xai/raw/assets/
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def fetch_image(url: str, dest: Path) -> bool:
    """Download a single image. Returns True on success."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            dest.write_bytes(resp.read())
        return True
    except Exception as e:
        print(f"[media] fetch failed {url}: {e}", file=sys.stderr)
        return False


def extract_media(tweets: list[dict], out_dir: Path) -> dict[str, str]:
    """Returns {tweet_id: relative_path_to_image} for tweets that have media."""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for t in tweets:
        tid = t.get("id", "unknown")
        # New schema: media_urls list with absolute pbs.twimg.com URLs
        media_urls = t.get("media_urls", []) or []
        if not media_urls:
            # Fallback: legacy schema (twitter_openapi_python media entities)
            media = t.get("media", []) or []
            if not media:
                ext = t.get("extended_entities", {}) or {}
                media = ext.get("media", [])
            if not media:
                continue
            m = media[0]
            url = m.get("media_url_https") or m.get("media_url") or m.get("url")
            if not url:
                continue
            media_urls = [url]

        url = media_urls[0]
        ext = "jpg"
        if "video" in url or "amplify_video" in url:
            ext = "jpg"  # thumbs are jpg
        if "." in url.split("?")[0].split("/")[-1]:
            tail = url.split("?")[0].split("/")[-1]
            if "." in tail and len(tail.split(".")[-1]) <= 5:
                ext = tail.split(".")[-1].lower()

        dest = out_dir / f"{tid}.{ext}"
        if fetch_image(url, dest):
            manifest[tid] = f"raw/assets/{tid}.{ext}"

    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="scored.json")
    ap.add_argument("--out-dir", required=True, help="xai/raw/assets/")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    manifest = extract_media(tweets, Path(args.out_dir))
    print(f"[media] downloaded {len(manifest)} images", file=sys.stderr)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
