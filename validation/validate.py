"""
Validates the derived measures in PR_Summary_Metrics.csv against an independent reference
built from GitHub data that the cleaner never uses, for the 30 randomly sampled PRs in
validation_sample.csv.

    python validation/validate.py      (run from the project folder; needs GITHUB_TOKEN in .env)

Measure                       Reference
-------                       ---------
review_rounds                 Timeline API: distinct commits that received a submitted review from a
                              non-bot, non-author account. The timeline keeps each review's commit
                              even after a force-push removed it from the PR.
num_comments                  Timeline API: submitted reviews from non-bot accounts.
num_bot_comments              Timeline API: comments, reviews and inline comments from bot accounts.
number_of_subsystems          Area labels that Zephyr's labeling rule assigns to the PR's changed files,
                              using MAINTAINERS.yml as it was when the PR was opened.
commits_before_first_review   Compare API: commits in the head the first human review was left on.
                              Only possible while GitHub still has that commit.

Writes validation/validation_results.csv (one row per PR) and validation/bot_accounts.csv
(every account seen, for checking the bot rule), and prints the agreement for each measure.
"""
import ast
import base64
import os
import re
import sys

import pandas as pd
import yaml

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_DIR, "data_mining"))
from mine import mine, request  # noqa: E402  (reuses the miner's token, retries and rate limiting)

API = "https://api.github.com/repos/zephyrproject-rtos/zephyr"
SAMPLE_CSV = os.path.join(PROJECT_DIR, "validation", "validation_sample.csv")
SUMMARY_CSV = os.path.join(PROJECT_DIR, "data_analysis", "clean_data", "PR_Summary_Metrics.csv")
RESULTS_CSV = os.path.join(PROJECT_DIR, "validation", "validation_results.csv")
ACCOUNTS_CSV = os.path.join(PROJECT_DIR, "validation", "bot_accounts.csv")


def is_bot(user):
    # Same rule as the cleaner, so a disagreement means the derivation is wrong, not the rule.
    # Whether the rule itself classifies accounts correctly is checked with bot_accounts.csv.
    login = (user or {}).get("login", "")
    return bool(user) and (user.get("type") == "Bot" or "[bot]" in login or login == "zephyrbot")


# ---- Zephyr's MAINTAINERS.yml path matching (copied from scripts/get_maintainer.py) ----
def get_match_fn(globs, regexes):
    if not (globs or regexes):
        return None
    regex = ""
    if globs:
        parts = []
        for glob in globs:
            part = glob.replace(".", "\\.").replace("*", "[^/]*").replace("?", "[^/]")
            if not glob.endswith("/"):
                part += "$"
            parts.append(part)
        regex += "^(?:{})".format("|".join(parts))
    if regexes:
        if regex:
            regex += "|"
        regex += "|".join(regexes)
    return re.compile(regex).search


maintainers_cache = {}


def area_labels_for(files, created_at):
    # MAINTAINERS.yml as of the PR's creation: the latest commit to it on main before that time.
    commits = request(f"{API}/commits", {"sha": "main", "path": "MAINTAINERS.yml", "until": created_at, "per_page": 1})
    sha = commits[0]["sha"]
    if sha not in maintainers_cache:
        content = request(f"{API}/contents/MAINTAINERS.yml", {"ref": sha})
        if content.get("encoding") == "base64" and content.get("content"):
            text = base64.b64decode(content["content"]).decode("utf-8")
        else:  # files over 1 MB come back without content; fetch the blob instead
            blob = request(f"{API}/git/blobs/{content['sha']}")
            text = base64.b64decode(blob["content"]).decode("utf-8")
        areas = []
        for area in yaml.safe_load(text).values():
            match = get_match_fn(area.get("files"), area.get("files-regex"))
            exclude = get_match_fn(area.get("files-exclude"), area.get("files-regex-exclude"))
            areas.append((match, exclude, area.get("labels") or []))
        maintainers_cache[sha] = areas

    labels = set()
    for path in files:
        for match, exclude, area_labels in maintainers_cache[sha]:
            if match and match(path) and not (exclude and exclude(path)):
                labels.update(area_labels)
    return {label for label in labels if label.startswith("area")}


def validate_pr(pr, row, accounts):
    author = row["committer"]
    timeline = mine(100, f"{API}/issues/{pr}/timeline", {"per_page": 100})

    reviewed_versions, human_reviews, bot_items = set(), 0, 0
    first_review = None
    for event in timeline:
        kind = event.get("event")
        if kind == "reviewed" and event.get("state") != "pending":
            user = event.get("user") or {}
            accounts[user.get("login")] = (user.get("type"), is_bot(user))
            if is_bot(user):
                bot_items += 1
                continue
            human_reviews += 1
            if user.get("login") != author:
                if event.get("commit_id"):
                    reviewed_versions.add(event["commit_id"])
                if first_review is None or event["submitted_at"] < first_review[0]:
                    first_review = (event["submitted_at"], event.get("commit_id"))
        elif kind == "commented":
            user = event.get("actor") or event.get("user") or {}
            accounts[user.get("login")] = (user.get("type"), is_bot(user))
            bot_items += is_bot(user)
        elif kind == "line-commented":
            for comment in event.get("comments", []):
                user = comment.get("user") or {}
                accounts[user.get("login")] = (user.get("type"), is_bot(user))
                bot_items += is_bot(user)

    # Commits in the head the first human review was left on, if GitHub still has that commit.
    # Compared against the PR's own base branch, since some PRs target release branches.
    pr_info = request(f"{API}/pulls/{pr}")
    reference_commits = None
    if first_review and first_review[1]:
        compare = request(f"{API}/compare/{pr_info['base']['ref']}...{first_review[1]}")
        if compare and compare.get("total_commits"):
            reference_commits = compare["total_commits"]

    files = [f["filename"] for f in mine(100, f"{API}/pulls/{pr}/files", {"per_page": 100})]
    expected_labels = area_labels_for(files, pr_info["created_at"])
    actual_labels = {label for label in ast.literal_eval(row["labels"]) if label.startswith("area")}

    return {
        "pr_number": pr,
        "derived_review_rounds": row["review_rounds"],
        "reference_review_rounds": len(reviewed_versions),
        "derived_human_reviews": row["num_comments"],
        "reference_human_reviews": human_reviews,
        "derived_bot_items": row["num_bot_comments"],
        "reference_bot_items": bot_items,
        "derived_subsystems": row["number_of_subsystems"],
        "reference_subsystems": len(expected_labels),
        "area_labels_on_pr": "; ".join(sorted(actual_labels)),
        "area_labels_from_maintainers": "; ".join(sorted(expected_labels)),
        "derived_commits_before_first_review": row["commits_before_first_review"],
        "commits_before_first_review_source": row["commits_before_first_review_source"],
        "reference_commits_before_first_review": reference_commits,
    }


def agreement(results, name, within_one=False):
    data = results.dropna(subset=[f"reference_{name}"])
    derived, reference = data[f"derived_{name}"].astype(float), data[f"reference_{name}"].astype(float)
    line = f"{name:<30} n={len(data):>2}  exact {100 * (derived == reference).mean():5.1f}%"
    if within_one:
        line += (f"  within ±1 {100 * ((derived - reference).abs() <= 1).mean():5.1f}%"
                 f"  MAE {(derived - reference).abs().mean():.2f}"
                 f"  Spearman {derived.corr(reference, method='spearman'):.2f}")
    print(line)


def main():
    sample = pd.read_csv(SAMPLE_CSV)
    summary = pd.read_csv(SUMMARY_CSV).set_index("pr_number")
    missing = [pr for pr in sample.pr_number if pr not in summary.index]
    if missing:
        print(f"Not in the current dataset, skipped: {missing}")

    accounts = {}
    rows = []
    for pr in sample.pr_number:
        if pr in summary.index:
            print(f"Validating PR {pr}...", flush=True)
            rows.append(validate_pr(pr, summary.loc[pr], accounts))

    results = pd.DataFrame(rows)
    results.to_csv(RESULTS_CSV, index=False)
    pd.DataFrame([{"login": login, "github_type": t, "classified_as_bot": b}
                  for login, (t, b) in sorted(accounts.items(), key=lambda a: str(a[0]))]).to_csv(ACCOUNTS_CSV, index=False)

    print(f"\nWrote {RESULTS_CSV} and {ACCOUNTS_CSV}\n")
    agreement(results, "review_rounds", within_one=True)
    agreement(results, "human_reviews", within_one=True)
    agreement(results, "bot_items", within_one=True)
    agreement(results, "subsystems", within_one=True)
    agreement(results, "commits_before_first_review", within_one=True)
    labels_match = (results.area_labels_on_pr == results.area_labels_from_maintainers).mean()
    print(f"{'area label sets identical':<30} n={len(results):>2}  {100 * labels_match:5.1f}%")


if __name__ == "__main__":
    main()
