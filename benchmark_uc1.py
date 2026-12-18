"""Run py benchmark_uc1.py or add a new CSV filename to save the batches."""
import csv
import platform
import sys
from cProfile import Profile
from statistics import median
from time import perf_counter_ns

from course import Consultation, TreatmentCourse
from demo import TODAY, sampleSystem

BATCHES, CALLS = 11, 20


def build(size, policy):
    s = sampleSystem()
    lead = s.practitioners["P1"]
    plan = TreatmentCourse("T1", s.clients["C1"], lead, TODAY, True)
    for i in range(size):
        plan.addItem(Consultation(f"I{i+1}", "Visit", lead.consultationFee, 60))
    if policy == "POL1":
        plan.applyInsurance(s.policies[policy])
    return plan.estimateCost


def measure(estimate, expected):
    start = perf_counter_ns()
    for _ in range(CALLS):
        total = estimate()
    elapsed = perf_counter_ns() - start
    if total != expected:
        raise ValueError(f"Expected {expected} GBP, got {total}")
    return elapsed


def fee_calls(estimate):
    profile = Profile()
    profile.runcall(estimate)  # One extra call outside the timed batches.
    return sum(x.callcount for x in profile.getstats()
               if x.code == Consultation.getCost.__code__)


def run():
    rows = []
    print(platform.system(), platform.machine(), platform.python_version())
    print("Items Policy GBP Median_us Min_us Max_us getCost_calls")
    for size in (10, 100, 1000):
        plans = [(p, build(size, p), size * fee) for p, fee in
                 (("None", 60), ("POL1", 66))]
        samples = {p: [] for p, _, _ in plans}
        for _, estimate, expected in plans:
            measure(estimate, expected)  # Discard one warm-up batch per plan.
        for b in range(BATCHES):
            order = plans if b % 2 == 0 else plans[::-1]
            for pos, (p, estimate, expected) in enumerate(order, 1):
                ns = measure(estimate, expected)
                us = ns / (CALLS * 1000)
                samples[p].append(us)
                rows.append((size, p, b + 1, pos, CALLS, ns, us, expected))
        for p, estimate, expected in plans:
            values = samples[p]
            print(size, p, expected, median(values), min(values), max(values),
                  fee_calls(estimate))
    return rows


if __name__ == "__main__":
    data = run()
    if len(sys.argv) == 2:
        with open(sys.argv[1], "x", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(("items", "policy", "batch", "position", "calls",
                             "batch_ns", "mean_us_per_call", "checked_gbp"))
            writer.writerows(data)
