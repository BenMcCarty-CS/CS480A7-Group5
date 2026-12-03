import numpy as np
import csv
import math
from scipy.stats import spearmanr

# Columns from raw_data/analyze.py's PR_Std_Devs.csv (the metrics in PR_Means.csv) that aren't
# already in PR_Summary_Metrics.csv. Spearman only uses ranks, so the raw values give the same
# result as the log z-score columns.
# Left out because they'd duplicate existing rows: lines_changed, additions, deletions,
# changed_files (same values), and time_to_merge_or_close_hours / time_spent_open_days
# (same ranking as time_spent_open_hours).
EXTRA_METRICS = {
    "num_area_labels": "num_area_labels",
    "committer_to_reviewer_comment_ratio": "committer_to_reviewer_comment_ratio",
    "commits_per_review_round": "commits_per_review_round",
    # analyze.py's review rounds (distinct code versions reviewed), not the difficulty measure below.
    "review_rounds": "review_rounds_reviewed_versions",
}


def load_extra_metrics(stdDevsFileName: str):
    """pr_number -> {metric: float or None} from PR_Std_Devs.csv. Blank cells become None."""
    extra = {}
    with open(stdDevsFileName, mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            extra[int(row["pr_number"])] = {
                metric: float(row[metric]) if row[metric] != "" else None for metric in EXTRA_METRICS
            }
    return extra


def analyse_data(cleanedDataFileName: str, outputFileName: str, stdDevsFileName: str):

    with open(cleanedDataFileName, mode='r', encoding='utf-8') as f:
        reader = csv.reader(f)
        next(reader)  # Uncomment to skip the header row
        data = np.array(list(reader))
    pr_numbers = data[:, 0].astype(int)
    for i in range(len(data[:,1])):
        if data[i, 1] == "merged":
            data[i, 1] = 1
        else:
            data[i, 1] = 0
    review_rounds = data[:, -4].astype(int)
    # Gets rid of review rounds
    data = np.delete(data, -4, axis=1)
    # Gets rid of pr number
    data = np.delete(data, 0, axis=1)
    # Gets rid of labels
    data = np.delete(data, 5, axis=1)
    # Gets rid of committer name
    data = np.delete(data, 9, axis=1)
    data = data.astype(float)

    data_types = ["status","lines_changed","additions","deletions","time_spent_open_hours","num_bot_comments","num_comments","num_commits","commits_per_comment", "changed_files","number_of_subsystems","deviation_from_average_time_spent_open","deviation_from_average_commits_per_comments"]
    i = 0
    with open(outputFileName, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Data Examined", "Spearman Correlation To Difficulty", "P-Value of Correlation"])
        for data_column in data.T:
            res = spearmanr(data_column, review_rounds)
            correlation = res.statistic
            pvalue = res.pvalue
            row = [data_types[i], f"{correlation:.3f}", f"{pvalue:.3f}"]
            # Higher correlation means that the value has a strong influence on difficulty! Very neat.
            print(f"Correlation between {data_types[i]} and difficulty: {correlation}")
            # Smaller p value (from what I recall below 0.05 is the standard) indicates that this correlation is almost certainly
            # not by chance and the two are associated. Can be a weak association though.
            print(f"P-value between {data_types[i]} and difficulty: {pvalue}")
            i += 1
            writer.writerow(row)

        # Extra metrics from analyze.py, matched to difficulty by PR number. A PR is skipped for a
        # metric if it isn't in PR_Std_Devs.csv or its value is blank (undefined) there.
        extra = load_extra_metrics(stdDevsFileName)
        difficulty_by_pr = dict(zip(pr_numbers, review_rounds))
        for metric, label in EXTRA_METRICS.items():
            pairs = [
                (extra[pr][metric], difficulty)
                for pr, difficulty in difficulty_by_pr.items()
                if pr in extra and extra[pr][metric] is not None
            ]
            values, difficulties = zip(*pairs)
            res = spearmanr(values, difficulties)
            correlation = res.statistic
            pvalue = res.pvalue
            print(f"Correlation between {label} and difficulty: {correlation} (n = {len(pairs)})")
            print(f"P-value between {label} and difficulty: {pvalue}")
            writer.writerow([label, f"{correlation:.3f}", f"{pvalue:.3f}"])

def main():
    print("Analyzing data...")
    analyse_data("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/statistical_analysis.csv", "raw_data/PR_Std_Devs.csv")
    print("Finished Analyzing!")



if __name__ == "__main__":
    main()