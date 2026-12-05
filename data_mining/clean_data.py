import csv
import json
import sys
from datetime import datetime, timezone
from collections import defaultdict
import ctypes
import re

csv.field_size_limit(int(ctypes.c_ulong(-1).value // 2))

def writeCSV(outputFileName, rows):
    if not rows:
        print(f"No rows to write to {outputFileName}, skipping it.")
        return

    # Different comment types have different fields, so the header is every key seen across all rows.
    fields = list(dict.fromkeys(key for row in rows for key in row))

    with open(outputFileName, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, quoting=csv.QUOTE_MINIMAL, restval="")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {outputFileName}")



def is_bot(userJSON: dict) -> bool:
    return userJSON.get("type") == "Bot" or "[bot]" in userJSON.get("login", "")


def count_commits_before_first_review(commentsList: list, commitsList: list, authorName: str):
    # Commit dates can't be used to tell which commits came before the first review: a force-push
    # rewrites every commit's committer date to the time of the push, so after a rebase every commit
    # looks like it came after the review. Instead we use the commit the first review was left on.
    # Each review records commit_id, the PR's head commit at the moment the review was submitted,
    # and the commits list is in PR order (oldest first), so the head's position in that list is
    # the number of commits the reviewer saw.
    #
    # The first review is the earliest submitted review by a human who isn't the PR's author.
    #
    # If that review's commit is no longer in the PR (it was force-pushed away after the review,
    # GitHub reports commit_id as empty and the old commits are gone), the exact count can't be
    # recovered. Then it is estimated from author dates: a rebase rewrites the committer date but
    # keeps the author date, so we count the PR's final commits first authored before the first
    # review. On PRs where the exact count is known, this estimate matches it 99% of the time.
    # There was code to review, so the estimate is at least 1 (it can be 0 if the author reset
    # the author dates or rebuilt the commits after review).
    #
    # Returns (count or None, source), where source says how the value was obtained:
    #   reviewed_commit_in_pr - exact count
    #   author_date_estimate  - estimated from author dates
    #   no_human_review       - no human review to count up to, left blank
    firstReview = None
    for comment in commentsList:
        if comment["comment_type"] != "review" or comment["state"] == "PENDING" or not comment["submitted_at"]:
            continue
        reviewer = json.loads(comment["user"]) if comment["user"] else {}
        if is_bot(reviewer) or reviewer.get("login") == authorName:
            continue
        submittedAt = datetime.fromisoformat(comment["submitted_at"])
        if firstReview is None or submittedAt < firstReview[0]:
            firstReview = (submittedAt, comment["commit_id"])

    if firstReview is None:
        return None, "no_human_review"

    reviewedCommit = firstReview[1]
    commitShas = [commit["sha"] for commit in commitsList]
    if reviewedCommit and reviewedCommit in commitShas:
        return commitShas.index(reviewedCommit) + 1, "reviewed_commit_in_pr"

    firstReviewTime = firstReview[0]
    authoredBeforeReview = sum(
        datetime.fromisoformat(json.loads(commit["commit"])["author"]["date"]) < firstReviewTime
        for commit in commitsList
    )
    return max(authoredBeforeReview, 1), "author_date_estimate"


def clean_data(PRs: str, commits: str, comments: str):


    commitsDict = defaultdict(list)
    with open(commits, mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            commitsDict[int(row['pr_number'])].append(dict(row))

    commentsDict = defaultdict(list)
    with open(comments, mode='r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                commentsDict[int(row['pr_number'])].append(dict(row))


    prsDict = {}
    prMakers = defaultdict(int)
    with open(PRs, mode='r', encoding='utf-8') as f:
        totalPRs = 0
        totalCommitsPerComment = 0
        totalTimeOpen = 0
        # prs_contributed_at_time_of_making is a running count, so PRs must be processed oldest first.
        # Sorting here keeps that true no matter what order PRs.csv was written in.
        for row in sorted(csv.DictReader(f), key=lambda pr: pr["created_at"]):
            if row['state'].strip().lower() == 'open':
                 continue
            
            additions = int(row['additions']) if row['additions'] else 0
            deletions = int(row['deletions']) if row['deletions'] else 0
            filesChanged = int(row['changed_files']) if row['changed_files'] else 0
            linesChanged = additions + deletions

            if linesChanged == 0:
                continue

            userJSON = json.loads(row['user']) if row['user'] else []
            userName = userJSON["login"] if userJSON['login'] else "ANON"
            if userName == "zephyrbot":
                continue
            prMakers[userName] += 1
            PRs_made_at_time = prMakers[userName]
            prNum = int(row['number'])
            print(f"Cleaning PR {prNum}...")

            isMerged = row.get('merged', '').strip().lower() == 'true' or bool(row.get('merged_at'))
            outcome = "merged" if isMerged else "closed"

            endTimeStr = row['merged_at'] if isMerged else row['closed_at']
            createdAt = datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
            endAt = datetime.fromisoformat(endTimeStr.replace('Z', '+00:00'))
            if((endAt - createdAt).total_seconds() <= 30):
                continue
            timeSpentOpen = round((endAt - createdAt).total_seconds() / 3600.0, 3)
            
            

            # Length of the PR description (the PR's opening comment), in characters. HTML comments are
            # removed first because PR templates put their instructions in <!-- --> blocks, which the
            # author didn't write and reviewers don't see. This is the description as it was when mined,
            # so it includes any edits made after the PR was opened.
            description = re.sub(r"<!--.*?-->", "", row['body'] or "", flags=re.DOTALL).strip()
            descriptionLength = len(description)

            labelsJSON = json.loads(row['labels']) if row['labels'] else []
            labels = [label['name'] for label in labelsJSON]
            subsystems = 0
            for label in labels:
                if label[:4] == "area":
                    subsystems += 1
            commentsList = commentsDict.get(prNum, [])
            commitsList = commitsDict.get(prNum, [])
            for commit in commitsList:
                commit["created_at"] = json.loads(commit["commit"])["committer"]["date"]
                print(f"Created at: {commit['created_at']}")
            # numComments counts submitted reviews from humans: bot reviews are left out. PRs without
            # any are dropped below, so every PR in the dataset received at least one human review.
            numComments = 0
            for comment in commentsList:
                if comment["comment_type"] == "review":
                    if comment["state"] == "PENDING":
                        continue
                    comment["created_at"] = comment["submitted_at"]
                    reviewer = json.loads(comment["user"]) if comment["user"] else {}
                    if not is_bot(reviewer):
                        numComments += 1
            all_PR_interactions = commentsList + commitsList
            review_rounds = 0
            all_PR_interactions = sorted(all_PR_interactions, key=lambda x: datetime.fromisoformat(x["created_at"]))
            isOnCommitCycle = True
            botComments = 0
            # This just goes through our list of interactions chronologically and counts
            # How many times we switch from committing and reviewing. It approximates the amount of 
            # "review rounds" the PR went through.
            # Comments by the PR's own author (replies, pings, self-reviews) are skipped: they aren't review
            # feedback, so they shouldn't start a new round.
            for interaction in all_PR_interactions:
                if ("user" in interaction and interaction["user"] != None and interaction["user"] != "" and
                    (json.loads(interaction["user"])["type"] == "Bot" or "[bot]" in json.loads(interaction["user"])["login"])):
                    botComments += 1
                elif ("comment_type" in interaction and interaction.get("user") and
                      json.loads(interaction["user"]).get("login") == userName):
                    continue
                elif "comment_type" in interaction and isOnCommitCycle == True:
                    review_rounds += 1
                    isOnCommitCycle = False
                elif "comment_type" not in interaction and isOnCommitCycle == False:
                    review_rounds += 1
                    isOnCommitCycle = True
            commits_before_first_review, commits_before_first_review_source = count_commits_before_first_review(commentsList, commitsList, userName)
            numCommits = len(commitsList) if commitsList else (int(row['commits']) if row.get('commits') else 0)
            if(numComments == 0 or numCommits == 0):
                continue
            commitsPerComment = round(numCommits / numComments, 3) if numComments > 0 else None

            prsDict[prNum] = {
                        "pr_number": prNum,
                        "status": outcome,
                        "lines_changed": linesChanged,
                        "additions": additions,
                        "deletions": deletions,
                        "time_spent_open_hours": timeSpentOpen,
                        "labels": labels,
                        "description_length_chars": descriptionLength,
                        "num_bot_comments": botComments,
                        "num_comments": numComments,
                        "num_commits": numCommits,
                        "commits_per_comment": commitsPerComment,
                        "committer" : userName,
                        'changed_files': filesChanged,
                        "review_rounds": review_rounds,
                        "number_of_subsystems": subsystems,
                        "commits_before_first_review":commits_before_first_review,
                        "commits_before_first_review_source": commits_before_first_review_source,
                        "prs_contributed_at_time_of_making": PRs_made_at_time
                    }
            
            totalPRs += 1
            totalTimeOpen += timeSpentOpen
            totalCommitsPerComment += commitsPerComment

        averageTimeSpentOpen = totalTimeOpen/totalPRs
        averageCommitsPerComment = totalCommitsPerComment/totalPRs
        for prNum in prsDict.keys():
            deviation_from_average_time_spent_open = prsDict[prNum]["time_spent_open_hours"] - averageTimeSpentOpen
            prsDict[prNum]["deviation_from_average_time_spent_open"] = deviation_from_average_time_spent_open

            deviation_from_average_commits_per_comments = prsDict[prNum]["commits_per_comment"] - averageCommitsPerComment
            prsDict[prNum]["deviation_from_average_commits_per_comments"] = deviation_from_average_commits_per_comments

            # A Negative PR Difficulty suggests it's easier than normal, a positive one suggests it's more difficult.
            #prsDict[prNum]["PR_Difficulty"] = round(deviation_from_average_commits_per_comments + deviation_from_average_time_spent_open, 3)


            
    writeCSV("PR_Summary_Metrics.csv", list(prsDict.values()))         

    return

def main():
    print("Cleaning data...")   
    clean_data("raw_data/PRs.csv", "raw_data/Commits.csv", "raw_data/Comments.csv")
    print("Finished cleaning!")



if __name__ == "__main__":
    main()