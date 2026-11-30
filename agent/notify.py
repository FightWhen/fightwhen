"""Prints a short note listing the stories published in this run (empty if none)."""
import json
import pathlib

path = pathlib.Path(__file__).resolve().parent / "published_now.json"
items = json.loads(path.read_text()) if path.exists() else []
if items:
    print("Published just now:\n")
    for s in items:
        print(f"- **{s['h']}** ({s['src']}) · id `{s['id']}`")
    print("\nTo take one down: Actions > Remove a story > Run workflow, and paste its id.")
