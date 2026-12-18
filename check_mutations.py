"""Run twelve small fault simulations on temporary copies of the program."""
import subprocess
import sys
import tempfile
from pathlib import Path

from test_uc1 import BoundaryTests

FAULTS = [
    ("course", ", *self.assistants)", ")"),
    ("lhm", "c.name.casefold() == appt.requesterName.casefold()",
     "c.name == appt.requesterName"),
    ("course", "if type(agreed) is not bool:", "if False:"),
    ("course", "def cancel(self, reason):\n        self.requirePlanning()",
     "def cancel(self, reason):"),
    ("course", 'if self.status != "ACTIVE" or not self.client.contact:', "if False:"),
    ("course", "def acknowledgeAllergies(self):\n        self.requirePlanning()",
     "def acknowledgeAllergies(self):"),
    ("lhm", "if appt.clientId and appt.clientId != decision:", "if False:"),
    ("lhm", "and c.contact == appt.requesterContact", ""),
    ("course", "isinstance(p, (Consultant, Surgeon)) and ", ""),
    ("course", "for p in people if p.contact", "for p in people"),
    ("course", "rounding=ROUND_HALF_UP", 'rounding="ROUND_HALF_EVEN"'),
    ("course", "tuple(dict.fromkeys(p.contact for p in people if p.contact))",
     "tuple(p.contact for p in people if p.contact)"),
]
BASE = ["test_uc1." + name for name in ("CourseTests", "WorkflowTests", "DemoTests")]
REVIEW = BASE + ["test_uc1.ReviewTests"]
PRIOR = REVIEW + ["test_uc1.BoundaryTests." + name for name in dir(BoundaryTests)
                  if name.startswith("test_") and name != "test_shared_practitioner_address"]
ROOT = Path(__file__).resolve().parent


def run(folder, suite):
    result = subprocess.run([sys.executable, "-B", "-m", "unittest", "-q", *suite],
                            cwd=folder, capture_output=True, text=True, timeout=20)
    log = result.stderr
    if result.returncode == 0 and "OK" in log:
        return "survived"
    failures = [s.split()[1] for s in log.splitlines() if s.startswith("FAIL:")]
    if not failures or "ERROR:" in log:
        raise RuntimeError(log)
    return ", ".join(failures)


def check():
    if run(ROOT, ["test_uc1"]) != "survived":
        raise RuntimeError("Run the unmodified suite first.")
    print("Fault | 31 tests | 47 tests | 55 tests | 56 tests")
    for index, (module, before, after) in enumerate(FAULTS, 1):
        with tempfile.TemporaryDirectory() as temp:
            for name in ("course", "lhm", "demo", "test_uc1"):
                path = ROOT / (name + ".py")
                source = path.read_text(encoding="utf-8")
                if name == module:
                    if source.count(before) != 1:
                        raise ValueError("Check the target of fault " + str(index))
                    source = source.replace(before, after)
                (Path(temp) / path.name).write_text(source, encoding="utf-8")
            print(index, run(temp, BASE), run(temp, REVIEW),
                  run(temp, PRIOR), run(temp, ["test_uc1"]), sep=" | ")


if __name__ == "__main__":
    check()
