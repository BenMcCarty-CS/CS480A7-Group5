"""
Runs the whole project from start to finish: mining, data cleaning, then every analysis.

    python run.py            # mine (skipped if raw data already exists), clean, analyze
    python run.py --remine   # mine even if raw data already exists

Mining needs a GitHub token in a .env file in this folder:  GITHUB_TOKEN=<your token>
Mining a fresh copy takes a long time. If it is interrupted, run this again and it picks up
where it left off (each PR is saved to raw_data/<number>.json as soon as it is mined).
"""
import argparse
import os
import shutil
import subprocess
import sys

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DATA_DIR = os.path.join(PROJECT_DIR, "raw_data")
CLEAN_DATA_DIR = os.path.join(PROJECT_DIR, "data_analysis", "clean_data")

RAW_CSVS = ["PRs.csv", "Comments.csv", "Commits.csv"]
SUMMARY_CSV = "PR_Summary_Metrics.csv"
ANALYSIS_MODELS = ["descriptive", "predictive", "pure_association"]
ANALYSIS_OUTPUTS = ["descriptive_statistics.csv", "analyzed_data_rank_regression_predictive.csv",
                    "analyzed_data_rank_regression_pure_association.csv"]


def run_script(script, *args):
    # Every script uses paths relative to the project folder, so they are all run from there.
    print(f"\n=== Running {script} {' '.join(args)} ===", flush=True)
    subprocess.run([sys.executable, os.path.join(PROJECT_DIR, script), *args], cwd=PROJECT_DIR, check=True)


def move_into(file_name, destination_dir):
    os.makedirs(destination_dir, exist_ok=True)
    source = os.path.join(PROJECT_DIR, file_name)
    destination = os.path.join(destination_dir, file_name)
    os.replace(source, destination)
    print(f"Moved {file_name} to {os.path.relpath(destination, PROJECT_DIR)}")


def raw_data_exists():
    return all(os.path.exists(os.path.join(RAW_DATA_DIR, name)) for name in RAW_CSVS)


def mine():
    if not os.path.exists(os.path.join(PROJECT_DIR, ".env")) and not os.getenv("GITHUB_TOKEN"):
        sys.exit("Mining needs a GitHub token: create a .env file in this folder containing GITHUB_TOKEN=<your token>.")

    # mine_prs.py saves each PR's JSON into raw_data/ and then writes the three raw CSVs into the
    # project folder. The cleaner reads them from raw_data/, so they are moved there.
    run_script(os.path.join("data_mining", "mine_prs.py"))
    for name in RAW_CSVS:
        move_into(name, RAW_DATA_DIR)


def clean():
    # clean_data.py reads raw_data/*.csv and writes PR_Summary_Metrics.csv into the project folder.
    # The analysis reads it from data_analysis/clean_data/, so it is moved there.
    run_script(os.path.join("data_mining", "clean_data.py"))
    move_into(SUMMARY_CSV, CLEAN_DATA_DIR)


def analyze():
    for model in ANALYSIS_MODELS:
        run_script(os.path.join("data_analysis", "analyze_data.py"), model)


def main():
    parser = argparse.ArgumentParser(description="Run the whole project: mining, cleaning and analysis.")
    parser.add_argument("--remine", action="store_true",
                        help="Mine from GitHub even if raw_data/ already holds PRs.csv, Comments.csv and Commits.csv.")
    args = parser.parse_args()

    print("Step 1/3: Mining")
    if raw_data_exists() and not args.remine:
        print("raw_data/ already has PRs.csv, Comments.csv and Commits.csv, so mining is skipped. "
              "Use 'python run.py --remine' to mine again.")
    else:
        mine()

    print("\nStep 2/3: Cleaning")
    clean()

    print("\nStep 3/3: Analysis")
    analyze()

    print("\nDone! Results are in data_analysis/clean_data/:")
    print(f"  {SUMMARY_CSV}")
    for output in ANALYSIS_OUTPUTS:
        print(f"  {output}")


if __name__ == "__main__":
    main()
