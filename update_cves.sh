#!/bin/bash -i

set -x
source ~/.bashrc

dt=$(date '+%d/%m/%Y %H:%M:%S');
echo "$dt"

ROOT=$(pwd)
CVES=~/documents/git/cvelistV5
conda activate patchsum
echo "activated conda env"
cd $CVES
git pull
echo $ROOT
ls
cd $ROOT
OUTPUT_PATH=$ROOT/cves
python -u update_cves.py --base_path $CVES --year_range='[1999, 2026]' --target_filepath $OUTPUT_PATH | tee update_cve_log.txt
python -u download_repos.py --year_range='[1999, 2026]' | tee download_repo_log.txt
python -u process.py | tee process_log.txt
python -u final_processing_parallel.py | tee final_processing_parallel_log.txt
