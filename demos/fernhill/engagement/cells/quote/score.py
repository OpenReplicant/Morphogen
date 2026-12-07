"""The scorer: how far the calculator's costs (stdin, `job_id<TAB>cost`) are from what the jobs cost.

MORPHOGEN_PRIVATE names a directory outside the repository with actuals.json, {job_id: actual cost}, for one
split (held out for verdicts, search for probes). Actual cost = supplier bills coded to the job + timesheet hours
x the labour rate. Prints one JSON object: mape (mean absolute error as a share of actual cost), bias (mean
signed error; negative means costs under-estimated), the share of jobs under-estimated, and each job's
error (`per_case`), for the judge's test across jobs.
"""

import json
import os
import sys
from pathlib import Path

actual = json.loads((Path(os.environ["MORPHOGEN_PRIVATE"]) / "actuals.json").read_text())
errs, by_job = [], {}
for line in sys.stdin:
    parts = line.split("\t")
    if len(parts) == 2 and parts[0] in actual:
        a = actual[parts[0]]
        e = (float(parts[1]) - a) / a
        errs.append(e)
        by_job[parts[0]] = abs(e)
missing = len(actual) - len(errs)
n = len(errs) or 1
# each job's own error (a job not costed counts as 1, its whole cost), so the judge can test across jobs
per_case = {job: {"group": job, "mape": by_job.get(job, 1.0)} for job in actual}
print(json.dumps({"mape": sum(abs(e) for e in errs) / n + missing, "bias": sum(errs) / n,
                  "under_share": sum(e < 0 for e in errs) / n, "jobs": len(errs), "per_case": per_case}))
