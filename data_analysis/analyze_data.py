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

def main():
    print("Analyzing data...")   
    analyse_data("data_analysis/clean_data/PR_Summary_Metrics.csv", "data_analysis/clean_data/analyzed_data.csv")
    print("Finished Analyzing!")



if __name__ == "__main__":
    main()