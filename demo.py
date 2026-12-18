"""Run py demo.py for a short example or py demo.py --plan to build a course."""
import argparse
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from course import (CheckUp, Client, Consultant, Consultation, ExternalHospital,
                    InsurancePolicy, RuleError, Surgeon, Operation, Medicine,
                    Prescription, Vaccination, ClinicalReport)
from lhm import Appointment, HistorySnapshot, LHMSystem, MedicalHistory, MedicalRecord


NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
TODAY = NOW.date()


def sampleSystem(multiple=False):
    system = LHMSystem(NOW)
    client = Client("C1", "Sam Lee", "sam@example.test", date(2000, 6, 10))
    other = Client("C2", "Ellis Ray", "ellis@example.test", date(1998, 5, 7))
    if multiple:
        # Two people have the same name and contact but different birth dates.
        other = replace(other, name=client.name, contact=client.contact)
    system.clients = {"C1": client, "C2": other}
    system.appointments["A1"] = Appointment("A1", client.name, client.contact, TODAY)
    system.appointments["A2"] = Appointment("A2", "Alex Green", "", TODAY)
    system.practitioners["P1"] = Consultant(
        "P1", "Dr Taylor", "lead@example.test", "General")
    system.practitioners["P2"] = Surgeon(
        "P2", "Dr Morgan", "assistant@example.test", "General")
    system.hospitals["H1"] = ExternalHospital("H1", "Example Hospital")
    system.policies["POL1"] = InsurancePolicy(
        "POL1", client, (("CONSULTATION", Decimal("0.10")),
                         ("MEDICINE", Decimal("0.02"))),
        (("TABLET", Decimal("0.03")),))
    system.policies["OTHER"] = InsurancePolicy("OTHER", other, ())
    records = (
        MedicalRecord(date(2026, 6, 2), "Review", "Sample allergy recorded",
                      "Sample allergy: review before adding medication"),
        MedicalRecord(date(2026, 8, 8), "Check-up", "Previous appointment"),
    )
    system.gateway.histories[client.id] = MedicalHistory(records)
    system.gateway.histories[other.id] = MedicalHistory(())
    system.replicas[client.id] = HistorySnapshot(
        client.id, records, NOW - timedelta(hours=2))
    return system


def choose(prompt, options, default):
    while True:
        answer = input(prompt).strip().lower() or default
        if answer in options:
            return answer
        print("Please choose", ", ".join(options))


def readFee():
    while True:
        entry = input("Check-up fee in GBP [15]: ").strip() or "15"
        try:
            fee = Decimal(entry)
            if fee.is_finite() and 0 <= fee <= 99999 and fee == round(fee, 2):
                return fee
        except InvalidOperation:
            pass
        print("Enter 0 to 99999 with up to two decimal places.")


def readBirthDate(today):
    while True:
        try:
            birth = date.fromisoformat(input("Date of birth (YYYY-MM-DD): ").strip())
            if birth <= today:
                return birth
        except ValueError:
            pass
        print("Enter a valid date on or before", today)


def selectClient(system, appointmentId):
    appointment = system.getAppointment(appointmentId)
    matches = system.findClientMatches(appointmentId)
    print("Appointment", appointmentId, "|", appointment.requesterName)
    for client in matches:
        print("Candidate:", client.id, client.name, client.contact, "| DOB:", client.dateOfBirth)

    if len(matches) == 1:
        answer = choose("Identity and record confirmed? [y]/n/new: ", ("y", "n", "new"), "y")
        decision = {"y": matches[0].id, "n": None, "new": "NEW"}[answer]
    elif matches:
        ids = {client.id.lower(): client.id for client in matches}
        answer = choose("Verified client ID, new if none belongs, or [stop]: ",
                        (*ids, "new", "stop"), "stop")
        decision = "NEW" if answer == "new" else ids.get(answer)
    else:
        print("No matching record.")
        decision = "NEW"

    if decision == "NEW":
        answer = choose("Identity verified and no existing record belongs to this client? y/[n]: ",
                        ("y", "n"), "n")
        system.verifyClient(appointmentId, answer == "y", "NEW")
        birth = readBirthDate(system.now.date())
        client = system.registerClient(appointment.requesterName, birth,
                                       appointment.requesterContact)
        decision = client.id
    else:
        system.verifyClient(appointmentId, decision is not None, decision)
    system.linkAppointmentToClient(appointmentId, decision)
    print("Linked client:", decision)
    return decision


def showPlan(course):
    print("End:", course.plannedEndDate, "| Estimate:", course.estimatedCost)
    for item in course.items:
        print(item.itemId, item.description, "GBP", item.getCost())
    for referral in course.referrals:
        print(referral.hospital.name, "GBP", referral.providerCharge)
    policy = course.coveringPolicy
    print("Policy:", policy.policyNo if policy else "None")
    print("Assistants:", ", ".join(p.name for p in course.assistants) or "None")


def buildPlan(system, course):
    cid = course.courseId
    nextId = 1
    print("Fictional GBP fees. Type the command shown beside an item.")
    while course.status == "PLANNED":
        showPlan(course)
        print("visit 60 | check 15 | operation 200 | vaccine 7 | report 3")
        print("review (warnings) | medicine 5 per pack | rx 3 | remove | refer 20")
        print("date | policy | quote | accept | decline | cancel")
        cmd = input("Plan> ").strip().lower()
        key = f"I{nextId}"
        fees = {
            "visit": Consultation(key, "Consultation", course.lead.consultationFee, 60),
            "check": CheckUp(key, "Check-up", Decimal("15")),
            "operation": Operation(key, "Operation", Decimal("100"), 2),
            "vaccine": Vaccination(key, "Vaccination", Decimal("7")),
            "report": ClinicalReport(key, "Report", Decimal("3")),
        }
        try:
            if cmd == "medicine":
                packs = int(input("Number of packs (1 to 100): "))
                if not 1 <= packs <= 100:
                    raise RuleError("Choose 1 to 100 packs.")
                fees[cmd] = Medicine(key, "Tablet packs", Decimal("5"), "TABLET",
                                     Decimal(packs))
            if cmd == "rx":
                drug = input("Medicine ID: ").strip().upper()
                fees[cmd] = Prescription(key, "Prescription", Decimal("3"), (drug,))
            if cmd in fees:
                system.addTreatmentItem(cid, fees[cmd])
                nextId += 1
            elif cmd == "review":
                if choose("Warnings reviewed? y/[n]: ", ("y", "n"), "n") == "y":
                    system.acknowledgeAllergies(cid)
            elif cmd == "remove":
                system.removeTreatmentItem(cid, input("Item ID: ").strip().upper())
            elif cmd == "refer":
                system.referClient(cid, "H1", Decimal("20"))
            elif cmd == "date":
                end = date.fromisoformat(input("End date YYYY-MM-DD: ").strip())
                system.changeDuration(cid, end)
            elif cmd == "policy":
                choices = [p.policyNo for p in system.policies.values()
                           if p.holder.id == course.client.id]
                if not choices:
                    raise RuleError("No policy on file.")
                print("Available:", *choices)
                system.applyInsurance(cid, input("Policy ID: ").strip().upper())
            elif cmd == "quote":
                print("Total GBP", system.estimateCost(cid))
            elif cmd in ("accept", "decline"):
                system.agreeCost(cid, cmd == "accept")
                if cmd == "decline":
                    print("Declined. Revise the plan or cancel.")
            elif cmd == "cancel":
                system.cancelTreatmentCourse(cid, input("Reason: "))
            else:
                print("Choose a listed command.")
        except RuleError as error:
            print("Cannot proceed:", error)
        except ValueError:
            print("Check the number or calendar date.")
    print(course.status, "|", course.cancellationReason or f"Agreed GBP {course.agreedCost}")
    if course.notifications:
        print("Simulated confirmation:", *course.notifications[-1].recipients)


def main(scenario="existing", plan=False):
    system = sampleSystem(multiple=scenario == "multiple")
    appointmentId = "A2" if scenario == "new" else "A1"
    print("LHM | Start Treatment Course | Fictional demo")
    print("Press Enter to use an answer shown in brackets.")
    clientId = selectClient(system, appointmentId)

    source = choose("History service [live]/offline: ", ("live", "offline"), "live")
    system.gateway.available = source == "live"
    system.analyseAllergies(clientId)
    report = system.printMedicalHistory(clientId, date.min, TODAY)
    for event in system.log:
        print(event)
    print(report.title)
    print(report.text)

    course = system.startTreatmentCourse(appointmentId, "P1")
    courseId = course.courseId
    print("Course", courseId, course.status, "| Lead:", course.lead.name)
    if plan:
        return buildPlan(system, course)
    visit = Consultation("I1", "Consultation", course.lead.consultationFee, 60)
    system.addTreatmentItem(courseId, visit)
    system.changeDuration(courseId, TODAY + timedelta(days=7))
    print("Planned end:", course.plannedEndDate)
    print("Consultation estimate: GBP", system.estimateCost(courseId))

    # An extra item changes the plan even if the entered amount is zero.
    fee = readFee()
    system.addTreatmentItem(courseId, CheckUp("I2", "Check-up", fee))
    print("Estimate after adding the check-up:", course.estimatedCost)
    if course.estimatedCost is None:
        print("Old estimate cleared. The course is still", course.status)
    print("Revised estimate: GBP", system.estimateCost(courseId))

    while True:
        answer = choose("Does the client accept? [y]/n: ", ("y", "n"), "y")
        status = system.agreeCost(courseId, answer == "y")
        if status == "ACTIVE":
            print(status, "| Agreed cost: GBP", course.agreedCost)
            if course.notifications:
                print("Simulated confirmation:", *course.notifications[-1].recipients)
            return
        print("Declined. Course is", status)
        if len(course.items) == 2:
            action = choose("Next action [cancel]/revise: ", ("cancel", "revise"), "cancel")
            if action == "revise":
                system.removeTreatmentItem(courseId, "I2")
                print("Check-up removed. New estimate: GBP", system.estimateCost(courseId))
                continue
        reason = "Client declined and ended planning."
        system.cancelTreatmentCourse(courseId, reason)
        print(course.status, "|", course.cancellationReason)
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start a fictional treatment course.")
    parser.add_argument("scenario", choices=("existing", "new", "multiple"),
                        nargs="?", default="existing")
    parser.add_argument("--plan", action="store_true", help="choose items, dates and insurance")
    args = parser.parse_args()
    try:
        main(args.scenario, args.plan)
    except (RuleError, EOFError) as error:
        print("Stopped:", error)
