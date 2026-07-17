"""
scaffold_review.py — LLM pre-write review for generated shell scripts
======================================================================

When `implement.scaffold()` is about to write `install.sh`, `test.sh`,
and `run.sh`, this module sends the to-be-written content to DeepSeek
and asks for a 2-3 sentence safety-focused review. The result is
written to `implementation/<slug>/REVIEW.md` so a human reviewer
can see what the LLM thinks the script does *before* they run it.

This is fail-soft: if `DEEPSEEK_API_KEY` is unset, or the call fails,
or the response is empty, we write a "review unavailable" REVIEW.md
and continue. The scaffold is never blocked on a successful review.

Cost: ~$0.001-0.005 per scaffold (small input, small output).
No image or multimodal — text only.

Usage:
    from scaffold_review import review_scaffold_with_llm

    review_text = review_scaffold_with_llm(
        slug="my-prototype",
        install_sh=install_text,
        test_sh=test_text,
        run_sh=run_text,
    )
    (out_dir / "REVIEW.md").write_text(review_text)
"""
import os
import sys
from datetime import datetime
from pathlib import Path


REVIEW_SYSTEM = """You are a precise shell-script safety reviewer for a research agent.

You will be shown three generated shell scripts (install.sh, test.sh, run.sh)
that the agent is about to write to disk. The scripts are scaffolds: they
are not executed automatically, but a human may run them later.

For EACH of the three scripts, produce a 1-2 sentence description of what
the script appears to do, and a single line of the form:

  safety: [low | medium | high]

Where:
  - low    = script does only safe, local operations (e.g., `python app.py`,
             `pytest tests/`, `mkdir build/`). No network, no sudo, no path
             escapes, no destructive ops.
  - medium = script touches the network OR modifies files outside the
             scaffold's own directory OR runs a long-lived process. Not
             dangerous, but the reviewer should read carefully.
  - high   = script does anything in the FORBIDDEN list: `sudo`, `curl | sh`,
             `wget | sh`, `rm -rf` outside its own dir, `chmod 777`, OR runs
             a binary that came from an unverified download.

Format your response as Markdown with three sections, one per script. Do
not add an intro or a conclusion. Be terse."""


def _call_deepseek_for_review(slug: str, install: str, test: str, run: str) -> str | None:
    """Send the three scripts to DeepSeek. Returns the review text or None."""
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        return None

    user_prompt = (
        f"Scaffold slug: `{slug}`\n\n"
        f"### install.sh\n```bash\n{install}\n```\n\n"
        f"### test.sh\n```bash\n{test}\n```\n\n"
        f"### run.sh\n```bash\n{run}\n```\n\n"
        f"Review each script. Use the format described in the system prompt."
    )

    import json
    import urllib.error
    import urllib.request

    payload = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": REVIEW_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": 600,
        "temperature": 0.1,
    }
    req = urllib.request.Request(
        "https://api.deepseek.com/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
            return data["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError, Exception) as e:
        print(f"  [scaffold_review] DeepSeek call failed: {e}", file=sys.stderr)
        return None


def review_scaffold_with_llm(
    slug: str,
    install_sh: str,
    test_sh: str,
    run_sh: str,
) -> str:
    """Build the REVIEW.md body. Always returns a string (never raises)."""
    timestamp = datetime.now().isoformat(timespec="seconds")
    header = (
        f"# REVIEW.md — LLM pre-write review for `{slug}`\n\n"
        f"_Generated {timestamp} by `scaffold_review.py`_  \n"
        f"_Model: deepseek-chat · temperature=0.1 · max_tokens=600_\n\n"
    )

    body = _call_deepseek_for_review(slug, install_sh, test_sh, run_sh)
    if not body:
        return (
            header
            + "## Review\n\n"
            + "_Review unavailable. Either `DEEPSEEK_API_KEY` is not set, the call "
            + "timed out, or the response was empty. The scaffold is still safe to "
            + "review manually; this file just lacks the LLM second opinion._\n"
        )

    return (
        header
        + "## What the LLM thought of these scripts\n\n"
        + "The three shell scripts below were sent to DeepSeek before being written. "
        + "The LLM was asked to describe what each does and rate its safety as "
        + "`low` (safe local ops), `medium` (network or out-of-dir writes), or "
        + "`high` (matches a FORBIDDEN pattern like `sudo`, `curl | sh`, `rm -rf` "
        + "outside its own dir).\n\n"
        + "If you see `safety: high`, **do not run the script** until you've read "
        + "it and understand why the LLM flagged it.\n\n"
        + "---\n\n"
        + body
        + "\n"
    )


if __name__ == "__main__":
    # Manual debug: take three files from argv and emit a review
    if len(sys.argv) != 4:
        print("Usage: python3 scaffold_review.py <slug> <install.sh path> <test.sh path>")
        sys.exit(1)
    slug, install_path, test_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    run_path = Path(sys.argv[3]).parent / "run.sh"
    if not run_path.exists():
        run_path = Path(sys.argv[3])  # fallback
    review = review_scaffold_with_llm(
        slug,
        install_path.read_text() if install_path.exists() else "",
        test_path.read_text() if test_path.exists() else "",
        run_path.read_text() if run_path.exists() else "",
    )
    print(review)
