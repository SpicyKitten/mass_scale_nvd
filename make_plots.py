import json
import pandas as pd
import seaborn as sns
import shutil
import matplotlib.pyplot as plt
from pathlib import Path

# Load JSON files
root = Path('./cves')

files = [("bugs_analysis.json", "Non-security"), ("sec_bugs_analysis.json", "Security")]
dfs = []
for fname, label in files:
    with open(root / fname) as f:
        df = pd.DataFrame.from_dict(json.load(f), orient="index")
        print(f'loaded {fname}')
        df["Bug Type"] = label
        dfs.append(df)

df = pd.concat(dfs, axis=0)
df['Bug Type'] = pd.Categorical(df['Bug Type'], categories=['Non-security', 'Security'], ordered=True)
metrics = [
    "deletions", "insertions", "lines", "files",
    "parents", "parent_deletions", "parent_insertions",
    "parent_lines", "parent_files"
]
for metric in metrics:
    df = df[df[metric] >= 0]

sns.set(style="whitegrid")
dash_patterns = [(2, 2, 1), (3, 3, 1)]  # one per hue

Path('./cves/ecdfs').mkdir(parents=True, exist_ok=True)

for metric in metrics:
    if metric not in df.columns:
        continue

    plt.figure(figsize=(6, 4), dpi=600)

    # Plot each hue separately to control dashes
    for hue_value, dashes in zip(df['Bug Type'].cat.categories, dash_patterns):
        subset = df[df['Bug Type'] == hue_value]
        sns.ecdfplot(data=subset, x=metric, linewidth=2, label=hue_value)
        plt.gca().lines[-1].set_dashes(dashes)

    plt.xlabel(metric)
    plt.ylabel("Commits (%)")
    plt.legend()  # legend now has correct labels
    plt.tight_layout()
    plt.savefig(f'cves/ecdfs/{metric}_ecdf.pdf', dpi=600, backend='pdf')
    plt.close()
    print(f'processed {metric} metric')

from scipy.stats import ks_2samp

results = {}

for metric in metrics:
    if metric not in df.columns:
        continue

    sec_vals = df[df["Bug Type"] == "Security"][metric]
    nonsec_vals = df[df["Bug Type"] == "Non-security"][metric]

    stat, pval = ks_2samp(sec_vals, nonsec_vals)
    results[metric] = {"KS Statistic": stat, "p-value": pval}

# Pretty-print results
import pprint
pprint.pprint(results)
