# UC1 – Start Treatment Course

This Python application uses fictional records to demonstrate how a practitioner verifies a client, reviews a medical history, builds a treatment plan and agrees a price. All data stays in memory. The program simulates confirmations without sending email.

## Run the demonstration

Use Python 3.10 or later. The project only uses the standard library. Open a terminal in the folder containing the six Python files. On Windows, run `py demo.py`. On Linux or macOS, use `python3` in place of `py`.

Press Enter four times to accept the defaults. Adding a £15 check-up clears the original £60 estimate. After the client accepts the £75 estimate, the course becomes active. To choose items and set a date yourself, run `py demo.py --plan`.

## Check the code

- `py -m unittest -v test_uc1` runs 56 tests.
- `py check_mutations.py` checks whether the tests detect 12 faults introduced into temporary copies.
- `py benchmark_uc1.py repeat.csv` records timings for the cost estimates. Choose a new filename for each run.

## Files

- `course.py` defines treatment items, prices and the course rules.
- `lhm.py` links appointments to clients and coordinates history retrieval and course creation.
- `demo.py` provides the sample data and console interface.
- `test_uc1.py`, `check_mutations.py` and `benchmark_uc1.py` contain the tests and experiments.
