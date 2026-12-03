"""
Computes per-PR metrics from the raw CSVs, then for every metric finds how many
standard deviations each PR is from the mean on a log scale (z-score of log(1 + value)).

Outputs (written next to this script):
    PR_Std_Devs.csv  - one row per PR: the raw value of each metric and its log-scale z-score
    PR_Means.csv     - one row per metric: raw mean, log mean/std, geometric mean, and PR count

PRs are filtered with the study-population exclusions from the README (drafts, no changes,
no comments of any type, open <= 30 seconds). Review rounds count the distinct code
versions that received reviewer feedback (see countReviewRounds); this differs from
data_mining/clean_data.py.
"""
import csv
import json
import math
import os
import statistics
from collections import defaultdict
from datetime import datetime

csv.field_size_limit(2**31 - 1)

HERE = os.path.dirname(os.path.abspath(__file__))
PRS_CSV = os.path.join(HERE, "raw_data/PRs.csv")
COMMITS_CSV = os.path.join(HERE, "raw_data/Commits.csv")
COMMENTS_CSV = os.path.join(HERE, "raw/_data/Comments.csv")
STD_DEVS_OUT = os.path.join(HERE, "data_analysis/PR_Std_Devs.csv")
MEANS_OUT = os.path.join(HERE, "data_analysis/PR_Means.csv")

# Metrics to compute z-scores for, in output order.
METRICS = [
    "time_to_merge_or_close_hours",
    "lines_changed",
    "additions",
    "deletions",
    "time_spent_open_days",
    "num_area_labels",
    "changed_files",
    "review_rounds",
    "committer_to_reviewer_comment_ratio",
    "commits_per_review_round",
]


def parseTime(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def parseUser(userField):
    """Returns (login, isBot) for a JSON user field, or (None, False) if missing."""
    if not userField:
        return None, False
    user = json.loads(userField)
    if not user:
        return None, False
    login = user.get("login") or ""
    isBot = user.get("type") == "Bot" or "[bot]" in login
    return login, isBot


def loadCommits():
    """pr_number -> list of commit datetimes."""
    commits = defaultdict(list)
    with open(COMMITS_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            date = json.loads(row["commit"])["committer"]["date"]
            commits[int(row["pr_number"])].append(parseTime(date))
    return commits


def loadComments():
    """pr_number -> list of (datetime, comment_type, login, isBot, commit_id).
    commit_id is the commit a review / review comment was made on ("" for issue comments).
    Pending reviews are dropped."""
    comments = defaultdict(list)
    with open(COMMENTS_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            commentType = row["comment_type"]
            if commentType == "review":
                if row["state"] == "PENDING":
                    continue
                when = parseTime(row["submitted_at"])
            else:
                when = parseTime(row["created_at"])
            if when is None:
                continue
            login, isBot = parseUser(row["user"])
            comments[int(row["pr_number"])].append((when, commentType, login, isBot, row["commit_id"]))
    return comments


REVIEW_FEEDBACK_TYPES = {"review", "review_comment"}


def countReviewRounds(comments, author):
    """Returns (rounds, usedFallback).

    A review round is one distinct version of the code (the head commit SHA a review or
    review comment was made on) that received reviewer feedback. Each push - including a
    rebase/force-push - creates a new head SHA, so this isn't fooled by rewritten commit dates.

    Reviewer feedback = submitted reviews and inline review comments from someone other
    than the PR author, excluding bots. Plain issue comments and the author's own replies
    don't count.

    Some feedback has no commit_id. If a PR has reviewer feedback but none of it has a
    commit_id, it is counted as 1 round (usedFallback = True) rather than 0."""
    feedback = [
        commitId
        for _, commentType, login, isBot, commitId in comments
        if commentType in REVIEW_FEEDBACK_TYPES and not isBot and login != author
    ]
    reviewedVersions = {commitId for commitId in feedback if commitId}
    if reviewedVersions:
        return len(reviewedVersions), False
    if feedback:
        return 1, True
    return 0, False


def buildMetrics():
    print("Loading commits...")
    commitsByPR = loadCommits()
    print("Loading comments (this takes a while)...")
    commentsByPR = loadComments()

    print("Computing per-PR metrics...")
    # Study-population funnel (see README): count of PRs remaining after each exclusion.
    funnel = {
        "initial (closed/merged)": 0,
        "after removing drafts": 0,
        "after removing PRs with no changes": 0,
        "after removing PRs with no comments": 0,
        "after removing PRs open <= 30 seconds": 0,
    }
    steps = list(funnel)
    fallbackRounds = 0
    prs = []
    with open(PRS_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["state"].strip().lower() == "open":
                continue
            funnel[steps[0]] += 1

            if row["draft"].strip().lower() == "true":
                continue
            funnel[steps[1]] += 1

            additions = int(row["additions"] or 0)
            deletions = int(row["deletions"] or 0)
            linesChanged = additions + deletions
            if linesChanged == 0:
                continue
            funnel[steps[2]] += 1

            prNum = int(row["number"])
            comments = commentsByPR.get(prNum, [])
            # Any comment type counts: issue comments, inline review comments, or submitted reviews.
            if not comments:
                continue
            funnel[steps[3]] += 1

            isMerged = row.get("merged", "").strip().lower() == "true" or bool(row.get("merged_at"))
            createdAt = parseTime(row["created_at"])
            endAt = parseTime(row["merged_at"] if isMerged else row["closed_at"])
            openSeconds = (endAt - createdAt).total_seconds()
            if openSeconds <= 30:
                continue
            funnel[steps[4]] += 1

            labels = json.loads(row["labels"]) if row["labels"] else []
            areaLabels = [label["name"] for label in labels if label["name"].lower().startswith("area")]

            author, _ = parseUser(row["user"])
            commitTimes = commitsByPR.get(prNum, [])
            numCommits = len(commitTimes) or int(row.get("commits") or 0)

            # Comments from the PR author vs. comments from other (non-bot) people.
            authorComments = sum(1 for _, _, login, isBot, _ in comments if not isBot and login == author)
            reviewerComments = sum(1 for _, _, login, isBot, _ in comments if not isBot and login != author)

            reviewRounds, usedFallback = countReviewRounds(comments, author)
            fallbackRounds += usedFallback

            prs.append({
                "pr_number": prNum,
                "status": "merged" if isMerged else "closed",
                "time_to_merge_or_close_hours": openSeconds / 3600.0,
                "lines_changed": linesChanged,
                "additions": additions,
                "deletions": deletions,
                "time_spent_open_days": openSeconds / 86400.0,
                # Undefined (None) for PRs with no area labels, so they don't drag down this metric.
                "num_area_labels": len(areaLabels) or None,
                "changed_files": int(row["changed_files"] or 0),
                "review_rounds": reviewRounds,
                # Undefined (None) when nobody but the author commented.
                "committer_to_reviewer_comment_ratio":
                    authorComments / reviewerComments if reviewerComments else None,
                # Undefined (None) when there were no review rounds.
                "commits_per_review_round": numCommits / reviewRounds if reviewRounds else None,
            })

    for step, count in funnel.items():
        print(f"  {step}: {count}")
    print(f"  PRs whose review rounds fell back to 1 (feedback without commit_id): {fallbackRounds}")
    return prs


def main():
    prs = buildMetrics()
    print(f"{len(prs)} PRs kept.")

    # Z-scores are computed on log(1 + value) because most metrics are heavily right-skewed
    # (a few huge PRs dominate the raw mean/std). log1p keeps zeros valid (log1p(0) = 0).
    stats = {}
    for metric in METRICS:
        values = [pr[metric] for pr in prs if pr[metric] is not None]
        logValues = [math.log1p(v) for v in values]
        logMean = statistics.fmean(logValues)
        logStd = statistics.pstdev(logValues, mu=logMean)
        stats[metric] = {
            "mean": statistics.fmean(values),
            "log_mean": logMean,
            "log_std": logStd,
            "n": len(values),
        }

    # Per-PR z-scores: (log1p(value) - log_mean) / log_std. Blank when the value is undefined or std is 0.
    rows = []
    for pr in prs:
        row = {"pr_number": pr["pr_number"], "status": pr["status"]}
        for metric in METRICS:
            value = pr[metric]
            s = stats[metric]
            row[metric] = "" if value is None else round(value, 4)
            if value is None or s["log_std"] == 0:
                row[f"{metric}_log_std_devs"] = ""
            else:
                row[f"{metric}_log_std_devs"] = round((math.log1p(value) - s["log_mean"]) / s["log_std"], 4)
        rows.append(row)

    with open(STD_DEVS_OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {STD_DEVS_OUT}")

    with open(MEANS_OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        # mean: plain mean of the raw values. log_mean / log_std: mean and std of log1p(value),
        # which are what the z-scores use. geometric_mean: expm1(log_mean), the log mean back in
        # the metric's original units (a "typical" PR).
        writer.writerow(["metric", "mean", "log_mean", "log_std_dev", "geometric_mean", "num_prs"])
        for metric in METRICS:
            s = stats[metric]
            writer.writerow([
                metric,
                round(s["mean"], 4),
                round(s["log_mean"], 4),
                round(s["log_std"], 4),
                round(math.expm1(s["log_mean"]), 4),
                s["n"],
            ])
    print(f"Wrote {len(METRICS)} rows to {MEANS_OUT}")


if __name__ == "__main__":
    main()
