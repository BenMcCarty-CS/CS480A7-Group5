import argparse
from typing import Counter

import numpy as np
import pandas as pd 
import csv
import math
from scipy.stats import spearmanr
import statsmodels.api as sm
from scipy.stats import rankdata
from statsmodels.stats.outliers_influence import variance_inflation_factor

OUTCOME_COLUMN_NAME = "review_rounds"
PREDICTORS_FOR_PREDICTION = ["commits_before_first_review","number_of_subsystems","prs_contributed_at_time_of_making", "additions", "deletions", "changed_files", "description_length_chars"] #removed fields to avoid collinearity, for example removed lines changed since it correllates with additons and deletions
PREDICTORS_FOR_PURE_ASSOCIATION = ["additions","deletions","commits_before_first_review","changed_files","number_of_subsystems","prs_contributed_at_time_of_making", "num_comments", "num_commits", "num_bot_comments","time_spent_open_hours", "description_length_chars"]

def convert_to_standardized_ranks(column_values: pd.Series) -> pd.Series:
    #Rank all the vlaues from 1st to nth, then we will rescale the ranks so that the mean is 0 STDdv is 1
    ranks = rankdata(column_values)
    standardized_ranks = (ranks - ranks.mean()) / ranks.std()
    return pd.Series(standardized_ranks, index=column_values.index)

def make_contributor_history(cleanedDataFileName: str):

    counts = Counter()
    with open(cleanedDataFileName, mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            counts[row["committer"]] += 1

    quartile1 = np.percentile(list(counts.values()), 25)

    xpDict = {committer: 0 if n <= quartile1 else 1 for committer, n in counts.items()}

    return xpDict, counts

def analyse_data_rank_regression(cleanedDataFileName: str, outputFileName: str, PREDICTORS: list):
   
    pull_requests = pd.read_csv(cleanedDataFileName)
    contributor_xp, contributor_prs_count = make_contributor_history(cleanedDataFileName)
    pull_requests["contributor_pr_count"] = pull_requests["committer"].map(contributor_prs_count)

    pull_requests = pull_requests.dropna(subset=PREDICTORS + [OUTCOME_COLUMN_NAME]).reset_index(drop=True) # dropping prs with any empty predictor values


    predictor_values = pull_requests[PREDICTORS].apply(convert_to_standardized_ranks)
    outcome_values = convert_to_standardized_ranks(pull_requests[OUTCOME_COLUMN_NAME])

    predictor_matrix = sm.add_constant(predictor_values)

    #each committer needs an ID number for the statmodel to work with them
    committer_id_per_pr = pd.factorize(pull_requests["committer"])[0]

    fitted_model = sm.OLS(outcome_values, predictor_matrix).fit(cov_type="cluster",cov_kwds={"groups": committer_id_per_pr})

    confidence_intervals = fitted_model.conf_int()

    with open(outputFileName, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Data Examined",
            "Standardized Coefficient",
            "P-Value",
            "CI Low",
            "CI High",
            "VIF (collinearity check)",
        ])

        for column_index, predictor_name in enumerate(PREDICTORS, start=1):
            vif = variance_inflation_factor(predictor_matrix.values, column_index)
            writer.writerow([
                    predictor_name,
                    f"{fitted_model.params[predictor_name]:.3f}",
                    f"{fitted_model.pvalues[predictor_name]:.3f}",
                    f"{confidence_intervals.loc[predictor_name, 0]:.3f}",
                    f"{confidence_intervals.loc[predictor_name, 1]:.3f}",
                    f"{vif:.2f}",
                ])

        writer.writerow([])
        writer.writerow(["R squared", f"{fitted_model.rsquared:.3f}"])
        writer.writerow(["PRs used", int(fitted_model.nobs)])
        writer.writerow(["Distinct contributors", len(set(committer_id_per_pr))])


    



def analyse_data(cleanedDataFileName: str, outputFileName: str):
    xpDict, counts = make_contributor_history(cleanedDataFileName)
    with open(cleanedDataFileName, mode='r', encoding='utf-8') as f:
        reader = csv.reader(f)
        next(reader)  # Uncomment to skip the header row
        data = np.array(list(reader))
        
        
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
            # Smaller p value indicates that this correlation is almost certainly
            # not by chance and the two are associated. Can be a weak association though.
            print(f"P-value between {data_types[i]} and difficulty: {pvalue}")
            i += 1 
            writer.writerow(row)

# Readable names for the descriptive statistics table, in the order they appear in the paper.
STUDY_VARIABLE_NAMES = {
    "review_rounds": "Review rounds (outcome)",
    "additions": "Additions",
    "deletions": "Deletions",
    "changed_files": "Changed files",
    "number_of_subsystems": "Subsystems affected",
    "prs_contributed_at_time_of_making": "Prior PRs by author",
    "commits_before_first_review": "Commits before first review",
    "description_length_chars": "Description length (characters)",
}

def describe_study_variables(cleanedDataFileName: str, outputFileName: str):
    # Median and interquartile range (25th to 75th percentile) of the outcome and every predictor in the
    # predictive model. All of them are heavily skewed counts, so these describe them better than mean and
    # standard deviation. They are computed over the same PRs the model uses.
    pull_requests = pd.read_csv(cleanedDataFileName)
    study_variables = [OUTCOME_COLUMN_NAME] + [name for name in STUDY_VARIABLE_NAMES if name in PREDICTORS_FOR_PREDICTION]
    pull_requests = pull_requests.dropna(subset=PREDICTORS_FOR_PREDICTION + [OUTCOME_COLUMN_NAME])

    with open(outputFileName, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Variable", "Median", "25th percentile", "75th percentile"])
        for column in study_variables:
            values = pull_requests[column]
            median, q1, q3 = values.median(), values.quantile(0.25), values.quantile(0.75)
            writer.writerow([STUDY_VARIABLE_NAMES.get(column, column), f"{median:g}", f"{q1:g}", f"{q3:g}"])
            print(f"{STUDY_VARIABLE_NAMES.get(column, column)}: median {median:g}, IQR {q1:g}-{q3:g}")
        writer.writerow([])
        writer.writerow(["PRs used", len(pull_requests)])


def main(model_type):
    print("Analyzing data...")   
    if model_type == "predictive":
        analyse_data_rank_regression("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/clean_data/analyzed_data_rank_regression_predictive.csv", PREDICTORS_FOR_PREDICTION)
    elif model_type == "pure_association":
        analyse_data_rank_regression("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/clean_data/analyzed_data_rank_regression_pure_association.csv", PREDICTORS_FOR_PURE_ASSOCIATION)
    elif model_type == "descriptive":
        describe_study_variables("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/clean_data/descriptive_statistics.csv")
    print("Finished Analyzing!")



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Select the kind of model you want to run on the data.")

    # Positional argument (required)
    parser.add_argument("name", type=str, help="'predictive', 'pure_association' or 'descriptive'. \n'predictive' will only run with data that can be useful in predicting PR outcomes, 'pure_association' runs with data that both can and can't be used in predictions, 'descriptive' writes the median and IQR of the study variables.")
    args = parser.parse_args()
    if args.name not in ("predictive", "pure_association", "descriptive"):
        raise ValueError("Invalid argument. Please use 'predictive', 'pure_association' or 'descriptive'.")
    
    main(args.name)
