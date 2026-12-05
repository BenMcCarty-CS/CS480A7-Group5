HOW TO RUN:
Required packages:
- requests
- python-dotenv
- numpy
- pandas
- scipy
- statsmodels
- pyyaml (validation only)

Mining also requires a GitHub personal access token. Create a file named .env in this folder containing:
    GITHUB_TOKEN=<your token>

if raw_data/ already contains PRs.csv, Comments.csv, and Commits.csv, mining is skipped so the existing data is resused.
then you can run from this folder using:
    python run.py

if you want to remine data use:
    python run.py --remine

To validate the derived measures against GitHub's timeline API (needs the same .env token), run:
    python validation/validate.py
It checks the 30 PRs in validation/validation_sample.csv and writes validation/validation_results.csv
and validation/bot_accounts.csv.

Our important checkpoints are a bit more special because they aren't marked by new unique files, but rather, mostly updates to our clean_data.py to add more metrics.

The artifacts we retrieved WERE through the observation period filter, so we start with a total of 60,506 pull requests in our time window. Then, we applied a 
variety of exclusions that slowly widdled down the total. First, we excluded any PR that was a draft, resulting in 57,950 PRs. We then removed any PRs that had
no changes, resulting in 57,785 PRs. We then removed any PRs that had no comments, resulting in 57,436 PRs, we then removed any PR open for 30 seconds or less,
bringing us our final total of 57,377 PRs in our data set. 
