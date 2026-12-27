#!/usr/bin/env python3
"""Describe a vault so a sensible config.json can be written for it. Read-only.

    python3 tools/inspect_vault.py /path/to/vault

Prints JSON: note count, top-level folders, the frontmatter fields in use and their
commonest values, and how daily notes seem to be kept. No note text is printed.
"""
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_index import frontmatter, read  # noqa: E402


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    vault = os.path.abspath(os.path.expanduser(sys.argv[1]))
    tops, keys, values, dated, total, links = Counter(), Counter(), {}, Counter(), 0, 0
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if not f.endswith(".md"):
                continue
            total += 1
            rel = os.path.relpath(os.path.join(root, f), vault).replace(os.sep, "/")
            top = rel.split("/")[0] if "/" in rel else "(vault root)"
            tops[top] += 1
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*\.md", f):
                dated[top] += 1
            try:
                text = read(os.path.join(root, f))
            except OSError:
                continue
            links += len(re.findall(r"\[\[", text))
            for k, v in frontmatter(text)[0].items():
                keys[k] += 1
                if len(v) <= 40 and "\n" not in v:
                    values.setdefault(k, Counter())[v] += 1
    print(json.dumps({
        "vault": vault,
        "is_obsidian_vault": os.path.isdir(os.path.join(vault, ".obsidian")),
        "notes": total,
        "wikilinks": links,
        "top_level_folders": dict(tops.most_common(25)),
        "folders_with_dated_file_names": dict(dated.most_common(5)),
        "frontmatter_fields": {k: {"notes": c, "common_values": dict(values.get(k, Counter()).most_common(8))}
                               for k, c in keys.most_common(15)},
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
