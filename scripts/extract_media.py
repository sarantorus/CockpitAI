"""
extract_media.py — Caption attached media for existing wiki pages
=================================================================

For each wiki page that references a `raw/assets/<tweet_id>.<ext>` image
but has no `media:` frontmatter, send the image to MiniMax M3 (which is
natively multimodal) and add a `media:` block to the page frontmatter.

This is a one-shot retroactive pass. The daily pipeline does NOT call
this — captions are added lazily by `catchup.py --ask --enrich-media`
or by a manual re-run with `--retroactive`.

Usage:
    # Retroactive pass: caption all joinable images across the wiki
    python3 extract_media.py --retroactive

    # Dry-run (mock M3, no API calls) — used by the gate
    python3 extract_media.py --retroactive --limit 1 --dry-run

    # Live pass on a single page (debug)
    python3 extract_media.py --page knowledge/trees-open-source-...

See `docs/planning/media-pipeline-IMPL.md` for the design.
"""
import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
RAW = XAI / "raw"
ASSETS = RAW / "assets"
DIFFS = XAI / "knowledge" / "_media_diffs.json"

# Load env (matches catchup.py and score_bookmarks.py pattern)
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ─────────────────────────────────────────────────────────────────────
# Frontmatter helpers
# ─────────────────────────────────────────────────────────────────────

def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Return (fm_dict, body) from a markdown file with YAML frontmatter."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    fm = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fm[key.strip()] = value.strip()
    return fm, text[end + 4:].lstrip()


def serialize_frontmatter(fm: dict, body: str) -> str:
    """Re-emit frontmatter + body. media: is rendered as a YAML list."""
    lines = ["---"]
    for key, value in fm.items():
        if key == "media" and isinstance(value, list):
            lines.append("media:")
            for item in value:
                lines.append(f"  - {{type: {item['type']}, source: {item['source']}, source_tweet_id: {item['source_tweet_id']}, caption: \"{item['caption']}\", confidence: {item['confidence']}}}")
        else:
            lines.append(f"{key}: {value}")
    lines.append("---")
    lines.append("")
    lines.append(body.rstrip())
    return "\n".join(lines) + "\n"


# ─────────────────────────────────────────────────────────────────────
# Tweet ID extraction
# ─────────────────────────────────────────────────────────────────────

def extract_tweet_ids(text: str) -> list[str]:
    """Pull all 15-20 digit tweet IDs from a markdown file."""
    ids = set()
    ids.update(re.findall(r'tweet:(\d{15,20})', text))
    ids.update(re.findall(r'/status/(\d{15,20})', text))
    return sorted(ids)


# ─────────────────────────────────────────────────────────────────────
# MiniMax M3 multimodal call
# ─────────────────────────────────────────────────────────────────────

CAPTION_SYSTEM = """You are a precise image captioner for a research wiki.
Output ONLY the caption text, 2-3 sentences. No bullet points, no preamble, no JSON.

Focus on:
- What the image shows (screenshot, chart, diagram, code, photo)
- Specific text/numbers/labels visible in the image
- Why it matters in context (the title/tweet text will be passed in)

If the image is too blurry, abstract, or empty to describe meaningfully, output exactly: SKIP"""


def _b64_image(path: Path) -> tuple[str, str]:
    """Read an image and return (media_type, base64 string)."""
    ext = path.suffix.lower().lstrip(".")
    media_type = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "gif": "image/gif",
        "webp": "image/webp",
    }.get(ext, "image/jpeg")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return media_type, b64


def call_minimax_multimodal(image_path: Path, context: str, dry_run: bool = False) -> str | None:
    """Send an image + context to the OpenRouter `vision` tier, return caption or None.

    The vision tier defaults to M3 (the only multimodal model the project was
    already using). OpenRouter's `images=` list lets us pass the base64 image
    data directly. 3-attempt retry is preserved.
    """
    if dry_run:
        return f"[dry-run mock caption for {image_path.name} in context: {context[:60]}]"

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print(f"  [media] OPENROUTER_API_KEY not set, skipping {image_path.name}", file=sys.stderr)
        return None

    media_type, b64 = _b64_image(image_path)
    image_block = {
        "type": "image_url",
        "image_url": {"url": f"data:{media_type};base64,{b64}"},
    }

    from llm_router import call_llm
    last_error = None
    for attempt in range(3):
        try:
            content = call_llm(
                "vision",
                CAPTION_SYSTEM,
                f"Context: {context}\n\nCaption this image in 2-3 sentences.",
                max_tokens=300,
                temperature=0.3,
                timeout=60,
                images=[image_block],
            )
            if content is None:
                last_error = "router returned None"
            else:
                content = content.strip()
                if content == "SKIP":
                    return None
                return content
        except Exception as e:
            last_error = e
        if attempt < 2:
            time.sleep(1 * (2 ** attempt))
    print(f"  [media] vision tier failed after 3 attempts for {image_path.name}: {last_error}", file=sys.stderr)
    return None


# ─────────────────────────────────────────────────────────────────────
# Page processing
# ─────────────────────────────────────────────────────────────────────

def find_asset_for_tweet(tweet_id: str) -> Path | None:
    """Return the asset file for a given tweet ID, or None."""
    for ext in ("jpg", "jpeg", "png", "gif", "webp"):
        p = ASSETS / f"{tweet_id}.{ext}"
        if p.exists():
            return p
    return None


def caption_page(page_path: Path, dry_run: bool = False) -> dict | None:
    """Caption all media for a single page. Returns a diff record or None."""
    text = page_path.read_text()
    fm, body = parse_frontmatter(text)

    if "media:" in text[:200] and "media: []" not in text[:200]:
        existing = fm.get("media", "")
        if existing and existing != "[]":
            return None  # Already captioned; idempotent skip

    tweet_ids = extract_tweet_ids(text)
    if not tweet_ids:
        return None

    title = fm.get("title", page_path.stem)
    media_items = []
    for tid in tweet_ids:
        asset = find_asset_for_tweet(tid)
        if not asset:
            continue
        context = f"Page: {title}"
        # Pull first paragraph from body for context
        first_para = body.split("\n\n", 1)[0].strip()[:300]
        if first_para:
            context += f"\nBody excerpt: {first_para}"
        caption = call_minimax_multimodal(asset, context, dry_run=dry_run)
        if not caption:
            continue
        media_items.append({
            "type": "image",
            "source": "pbs.twimg" if asset.suffix.lower() in {".jpg", ".jpeg", ".png"} else "other",
            "source_tweet_id": tid,
            "caption": caption.replace('"', "'"),
            "confidence": "high" if not dry_run else "mock",
        })

    if not media_items:
        return None

    return {
        "page": str(page_path.relative_to(XAI)),
        "tweet_ids": tweet_ids,
        "media_added": media_items,
    }


def apply_diff(page_path: Path, media_items: list[dict]) -> None:
    """Write the media: block into the page's frontmatter."""
    text = page_path.read_text()
    fm, body = parse_frontmatter(text)
    fm["media"] = media_items
    fm["updated"] = __import__("datetime").date.today().isoformat()
    page_path.write_text(serialize_frontmatter(fm, body))


def collect_wiki_pages() -> list[Path]:
    """All knowledge, must_try, implementation pages."""
    pages = []
    for sub in ("knowledge", "must_try", "implementation"):
        pages.extend(sorted((XAI / sub).glob("*.md")))
    return pages


# ─────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retroactive", action="store_true",
                    help="caption all joinable images across the wiki (one-shot)")
    ap.add_argument("--page", help="caption a single page (debug)")
    ap.add_argument("--limit", type=int, default=0,
                    help="cap on pages processed (0 = no cap)")
    ap.add_argument("--dry-run", action="store_true",
                    help="mock M3 call, no API spend, no file writes")
    ap.add_argument("--skip-media", action="store_true",
                    help="no-op, exit 0 (for daily pipeline opt-out)")
    args = ap.parse_args()

    if args.skip_media:
        print("[media] --skip-media set, exiting", file=sys.stderr)
        return 0

    if not args.retroactive and not args.page:
        ap.error("must pass --retroactive or --page")

    if args.page:
        page = XAI / args.page
        if not page.exists():
            print(f"[media] page not found: {page}", file=sys.stderr)
            return 1
        diff = caption_page(page, dry_run=args.dry_run)
        if diff and not args.dry_run:
            apply_diff(page, diff["media_added"])
            print(f"  [media] updated: {page.name} ({len(diff['media_added'])} captions)")
        elif diff and args.dry_run:
            print(f"  [media] would update: {page.name} ({len(diff['media_added'])} captions)")
        else:
            print(f"  [media] no media to caption: {page.name}")
        return 0

    # Retroactive pass
    pages = collect_wiki_pages()
    if args.limit:
        pages = pages[: args.limit]

    diffs = []
    for i, page in enumerate(pages, 1):
        diff = caption_page(page, dry_run=args.dry_run)
        if diff:
            if not args.dry_run:
                apply_diff(page, diff["media_added"])
            diffs.append(diff)
            print(f"  [{i}/{len(pages)}] {page.name}: +{len(diff['media_added'])} caption(s)")
        else:
            print(f"  [{i}/{len(pages)}] {page.name}: skip (no media or already captioned)")

    if not args.dry_run and diffs:
        DIFFS.write_text(json.dumps({
            "updated": __import__("datetime").datetime.now().isoformat(),
            "count": len(diffs),
            "diffs": diffs,
        }, indent=2) + "\n")
        print(f"\n[media] wrote {DIFFS.relative_to(XAI)} with {len(diffs)} diffs")
    elif args.dry_run:
        print(f"\n[media] dry-run: would have captioned {len(diffs)} page(s)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
