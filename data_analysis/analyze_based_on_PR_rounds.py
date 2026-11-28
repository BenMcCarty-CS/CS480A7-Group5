import numpy as np
import csv
import math
from scipy.stats import spearmanr

def analyse_data(cleanedDataFileName: str, outputFileName: str):

    with open(cleanedDataFileName, mode='r', encoding='utf-8') as f:
        reader = csv.reader(f)
        next(reader)  # Uncomment to skip the header row
        data = np.array(list(reader))
    for i in range(len(data[:,1])):
        if data[i, 1] == "merged":
            data[i, 1] = 1
        else:
            data[i, 1] = 0
    review_rounds = data[:, -3].astype(int)
    # Gets rid of review rounds
    data = np.delete(data, -3, axis=1)
    # Gets rid of pr number
    data = np.delete(data, 0, axis=1)
    # Gets rid of labels
    data = np.delete(data, 5, axis=1)
    # Gets rid of committer name
    data = np.delete(data, 9, axis=1)
    data = data.astype(float)

    data_types = ["status","lines_changed","additions","deletions","time_spent_open_hours","num_bot_comments","num_comments","num_commits","commits_per_comment", "changed_files","deviation_from_average_time_spent_open","deviation_from_average_commits_per_comments"]
    i = 0
    for data_column in data.T:
        res = spearmanr(data_column, review_rounds)
        # Higher correlation means that the value has a strong influence on difficulty! Very neat.
        print(f"Correlation between {data_types[i]} and difficulty: {res.statistic}")
        # Smaller p value (from what I recall below 0.05 is the standard) indicates that this correlation is almost certainly
        # not by chance and the two are associated. Can be a weak association though.
        print(f"P-value between {data_types[i]} and difficulty: {res.pvalue}")
        i += 1 

def main():
    print("Analyzing data...")   
    analyse_data("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/clean_data/analyzed_data.csv")
    print("Finished Analyzing!")



if __name__ == "__main__":
    main()