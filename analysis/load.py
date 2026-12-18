"""The one place where batch folders are read.

A batch folder is runs/<batch>/ as written by tools/run_batch.py: jobs.txt, checks.csv,
build.txt, header_*.txt, runs/<tag>.csv.
"""
import csv
import os


def read_jobs(batch_dir):
    """[(tag, labels, flags)] in job-list order."""
    out = []
    with open(os.path.join(batch_dir, 'jobs.txt')) as f:
        for line in f:
            if line.strip() and not line.startswith('#'):
                tag, labels, flags = line.rstrip('\n').split('\t')
                out.append((tag, labels, flags))
    return out


def final_checks(batch_dir):
    """{tag: checks row of its last attempt}. A run counts only if that row has valid == '1'."""
    final = {}
    with open(os.path.join(batch_dir, 'checks.csv'), newline='') as f:
        for r in csv.DictReader(f):
            final[r['tag']] = r
    return final
