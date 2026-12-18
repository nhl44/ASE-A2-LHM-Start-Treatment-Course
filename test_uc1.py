"""Run from this folder with: python -m unittest -v"""
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

import demo
from course import (CheckUp, ClinicalReport, Consultation, Medicine, Operation,
                    Prescription, RuleError, Surgeon, Vaccination)
from demo import TODAY, sampleSystem


class CourseTests(unittest.TestCase):
    def setUp(self):
        self.system = sampleSystem()
        self.system.verifyClient("A1", True, "C1")
        self.system.linkAppointmentToClient("A1", "C1")
        self.system.analyseAllergies("C1")
        self.system.printMedicalHistory("C1", TODAY - timedelta(days=365), TODAY)
        self.course = self.system.startTreatmentCourse("A1", "P1")
        self.course.changeDuration(TODAY + timedelta(days=7))

    def quote(self):
        self.course.addItem(Consultation("I1", "Review", Decimal("30"), 60))
        self.assertEqual(self.course.estimateCost(), Decimal("60.00"))

    def test_revised_estimate(self):
        self.quote()
        self.course.addItem(CheckUp("I2", "Check-up", Decimal("15")))
        self.assertIsNone(self.course.estimatedCost)
        with self.assertRaises(RuleError):
            self.course.agree(True)
        self.assertEqual(self.course.status, "PLANNED")
        self.assertIsNone(self.course.agreedCost)
        self.assertEqual(self.course.estimateCost(), Decimal("75.00"))
        self.assertEqual(self.course.agree(True), "ACTIVE")
        self.assertEqual(self.course.agreedCost, Decimal("75.00"))

    def test_free_item_still_changes_the_plan(self):
        self.quote()
        self.course.addItem(CheckUp("I2", "Free check-up", Decimal("0")))
        self.assertIsNone(self.course.estimatedCost)
        with self.assertRaises(RuleError):
            self.system.agreeCost(self.course.courseId, True)
        self.assertEqual(self.course.status, "PLANNED")
        self.assertIsNone(self.course.agreedCost)
        self.assertFalse(self.course.notifications)
        self.assertEqual(self.course.estimateCost(), Decimal("60.00"))
        self.assertEqual(self.system.agreeCost(self.course.courseId, True), "ACTIVE")

    def test_empty_plan(self):
        with self.assertRaises(RuleError):
            self.course.estimateCost()
        self.assertIsNone(self.course.estimatedCost)
        with self.assertRaises(RuleError):
            self.course.agree(True)

    def test_allergy_and_prescription_gate(self):
        drug = Medicine("M1", "Demo item", Decimal("5"), "TABLET", Decimal("2"))
        rx = Prescription("R1", "Fee", Decimal("3"), ("M1",))
        for item in (drug, rx):
            with self.assertRaisesRegex(RuleError, "Acknowledge"):
                self.course.addItem(item)
        self.course.acknowledgeAllergies()
        with self.assertRaisesRegex(RuleError, "same course"):
            self.course.addItem(rx)
        self.course.addItem(drug)
        self.course.addItem(rx)
        self.assertEqual(self.course.estimateCost(), Decimal("13.00"))

    def test_wrong_policy_preserves_quote(self):
        self.quote()
        with self.assertRaises(RuleError):
            self.system.applyInsurance(self.course.courseId, "OTHER")
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))

    def test_decline_revise_and_notify(self):
        self.quote()
        cid = self.course.courseId
        self.assertEqual(self.system.agreeCost(cid, False), "PLANNED")
        self.assertFalse(self.course.notifications)
        self.system.addTreatmentItem(cid, CheckUp("I2", "Check-up", Decimal("15")))
        self.system.estimateCost(cid)
        self.system.removeTreatmentItem(cid, "I2")
        self.assertIsNone(self.course.estimatedCost)
        self.assertEqual(self.system.estimateCost(cid), Decimal("60.00"))
        self.system.agreeCost(cid, True)
        notice, = self.course.notifications
        self.assertIsNotNone(notice.sentAt)
        self.assertEqual(notice.recipients, ("sam@example.test", "lead@example.test"))
        with self.assertRaises(RuleError):
            self.system.agreeCost(cid, True)
        self.assertEqual(len(self.course.notifications), 1)

    def test_duration_referral_and_policy_clear_old_price(self):
        self.quote()
        cid = self.course.courseId
        self.system.changeDuration(cid, self.course.plannedEndDate)
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))
        self.system.changeDuration(cid, TODAY + timedelta(days=10))
        self.assertIsNone(self.course.estimatedCost)
        self.system.estimateCost(cid)
        self.system.referClient(cid, "H1", Decimal("20"))
        self.assertIsNone(self.course.estimatedCost)
        self.assertEqual(self.system.estimateCost(cid), Decimal("80.00"))
        self.system.applyInsurance(cid, "POL1")
        self.assertIsNone(self.course.estimatedCost)
        self.assertEqual(self.system.estimateCost(cid), Decimal("86.00"))
        self.system.applyInsurance(cid, "POL1")
        self.assertEqual(self.course.estimatedCost, Decimal("86.00"))

    def test_both_medicine_rates(self):
        self.course.acknowledgeAllergies()
        self.course.addItem(Medicine("M1", "Demo", Decimal("10"), "TABLET", Decimal("2")))
        self.system.applyInsurance(self.course.courseId, "POL1")
        # GBP 20 plus 2% category and 3% type surcharge.
        self.assertEqual(self.course.estimateCost(), Decimal("21.00"))

    def test_cancel_is_final_for_planning(self):
        self.quote()
        with self.assertRaises(RuleError):
            self.system.cancelTreatmentCourse(self.course.courseId, "   ")
        self.assertEqual(self.course.status, "PLANNED")
        self.system.cancelTreatmentCourse(self.course.courseId, "Planning stopped")
        self.assertEqual(self.course.status, "CANCELLED")
        self.assertIn("Planning stopped", self.system.log[-1])
        with self.assertRaises(RuleError):
            self.course.agree(True)
        self.assertIsNone(self.course.agreedCost)

    def test_only_eligible_assistants(self):
        self.system.practitioners["P3"] = Surgeon("P3", "Pat", "", "General", (TODAY,))
        self.system.practitioners["P4"] = Surgeon("P4", "Kim", "", "Other")
        self.system.addTreatmentItem(self.course.courseId,
                                     Operation("O1", "Operation", Decimal("100"), 2))
        self.assertEqual([p.id for p in self.course.assistants], ["P2"])
        self.assertEqual(self.course.estimateCost(), Decimal("200.00"))

    def test_warning_flags_are_read_only(self):
        self.assertTrue(self.course.allergyFlagged)
        with self.assertRaises(AttributeError):
            self.course.allergiesAcknowledged = True
        with self.assertRaises(AttributeError):
            self.course.allergyFlagged = False
        drug = Medicine("M1", "Sample", Decimal("2"), "TABLET", Decimal("1"))
        with self.assertRaises(RuleError):
            self.system.addTreatmentItem(self.course.courseId, drug)
        self.system.acknowledgeAllergies(self.course.courseId)
        self.system.addTreatmentItem(self.course.courseId, drug)
        self.assertEqual(self.course.items, (drug,))

    def test_only_an_operation_needs_assistants(self):
        self.quote()
        cid = self.course.courseId
        self.assertEqual(self.system.allocateAssistants(cid), [])
        self.assertFalse(self.course.assistants)
        self.system.addTreatmentItem(cid, Operation("O1", "Operation", Decimal("30"), 2))
        self.assertEqual([p.id for p in self.course.assistants], ["P2"])
        self.system.removeTreatmentItem(cid, "O1")
        self.assertFalse(self.course.assistants)
        self.system.estimateCost(cid)
        self.system.agreeCost(cid, True)
        self.assertNotIn("assistant@example.test", self.course.notifications[0].recipients)

    def test_unknown_references_preserve_estimate(self):
        self.quote()
        cid = self.course.courseId
        with self.assertRaisesRegex(RuleError, "policy"):
            self.system.applyInsurance(cid, "MISSING")
        with self.assertRaisesRegex(RuleError, "hospital"):
            self.system.referClient(cid, "MISSING", Decimal("20"))
        self.assertIsNone(self.course.coveringPolicy)
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))
        self.assertEqual(self.system.estimateCost(cid), Decimal("60.00"))

    def test_duplicate_item_preserves_estimate(self):
        self.quote()
        with self.assertRaises(RuleError):
            self.course.addItem(CheckUp("I1", "Duplicate", Decimal("12")))
        self.assertEqual(len(self.course.items), 1)
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))

    def test_negative_charges_rejected(self):
        self.quote()
        with self.assertRaises(RuleError):
            CheckUp("I2", "Check-up", Decimal("-0.01"))
        with self.assertRaises(RuleError):
            self.system.referClient(self.course.courseId, "H1", Decimal("-1"))
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))

    def test_invalid_end_date_preserves_plan(self):
        self.quote()
        with self.assertRaises(RuleError):
            self.course.changeDuration(TODAY - timedelta(days=1))
        self.assertEqual(self.course.plannedEndDate, TODAY + timedelta(days=7))
        self.assertEqual(self.course.estimatedCost, Decimal("60.00"))

    def test_remove_prescription_before_medicine(self):
        self.course.acknowledgeAllergies()
        self.course.addItem(Medicine("M", "Sample", Decimal("2"), "TABLET", Decimal("1")))
        self.course.addItem(Prescription("R", "Fee", Decimal("3"), ("M",)))
        self.course.estimateCost()
        with self.assertRaises(RuleError):
            self.course.removeItem("M")
        self.assertEqual(self.course.estimatedCost, Decimal("5.00"))
        self.course.removeItem("R")
        self.course.removeItem("M")
        self.assertFalse(self.course.items)

    def test_other_fixed_fees_and_active_course(self):
        self.course.addItem(Vaccination("V", "Vaccination", Decimal("7")))
        self.course.addItem(ClinicalReport("R", "Report", Decimal("3")))
        self.assertEqual(self.course.estimateCost(), Decimal("10.00"))
        self.course.agree(True)
        with self.assertRaises(RuleError):
            self.course.removeItem("R")
        self.assertEqual(self.course.agreedCost, Decimal("10.00"))

    def test_remove_last_operation_directly(self):
        self.quote()
        cid = self.course.courseId
        for oid in ("O1", "O2"):
            self.system.addTreatmentItem(cid, Operation(oid, "Operation", Decimal("30"), 2))
        self.course.removeItem("O1")
        self.assertEqual([p.id for p in self.course.assistants], ["P2"])
        self.assertEqual(self.course.estimateCost(), Decimal("120.00"))
        self.course.removeItem("O2")
        self.assertFalse(self.course.assistants)
        self.assertIsNone(self.course.estimatedCost)
        self.assertEqual(self.system.estimateCost(cid), Decimal("60.00"))
        self.system.agreeCost(cid, True)
        notice, = self.course.notifications
        self.assertEqual(notice.recipients, ("sam@example.test", "lead@example.test"))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.system = sampleSystem()

    def link(self):
        self.system.verifyClient("A1", True, "C1")
        self.system.linkAppointmentToClient("A1", "C1")

    def test_unresolved_verification_stops_before_registration(self):
        for verified, owner in [(False, "NEW"), (True, None)]:
            with self.assertRaises(RuleError):
                self.system.verifyClient("A1", verified, owner)
            with self.assertRaises(RuleError):
                self.system.registerClient("Sam Lee", TODAY, "sam@example.test")
            with self.assertRaises(RuleError):
                self.system.linkAppointmentToClient("A1", "C1")
            self.assertIsNone(self.system.appointments["A1"].clientId)
            self.assertEqual(len(self.system.clients), 2)
            self.assertFalse(self.system.courses)

    def test_new_client_without_contact(self):
        self.system.verifyClient("A2", True, "NEW")
        client = self.system.registerClient("Alex Green", TODAY - timedelta(days=9000), "")
        self.system.linkAppointmentToClient("A2", client.id)
        self.assertEqual(self.system.analyseAllergies(client.id), [])
        report = self.system.printMedicalHistory(client.id, TODAY, TODAY)
        self.assertIn("No records", report.text)
        course = self.system.startTreatmentCourse("A2", "P1")
        course.addItem(CheckUp("I1", "Free check-up", Decimal("0")))
        course.estimateCost()
        with self.assertRaises(RuleError):
            course.agree(True)
        course.changeDuration(TODAY)
        course.estimateCost()
        self.system.agreeCost(course.courseId, True)
        self.assertEqual(course.agreedCost, Decimal("0.00"))
        self.assertFalse(course.notifications)

    def test_one_snapshot_and_one_course(self):
        self.link()
        self.system.analyseAllergies("C1")
        self.system.gateway.available = False
        report = self.system.printMedicalHistory("C1", TODAY - timedelta(days=365), TODAY)
        self.assertIn("Sample allergy recorded", report.text)
        self.assertNotIn("incomplete", report.text)
        self.assertFalse(self.system.log)
        self.system.startTreatmentCourse("A1", "P1")
        self.assertIsNone(self.system.currentSnapshot)
        with self.assertRaises(RuleError):
            self.system.startTreatmentCourse("A1", "P1")
        self.assertEqual(len(self.system.courses), 1)

    def test_e1_valid_replica(self):
        self.link()
        self.system.gateway.available = False
        self.assertTrue(self.system.analyseAllergies("C1"))
        self.assertIn("E1", self.system.log[0])
        report = self.system.printMedicalHistory("C1", TODAY - timedelta(days=365), TODAY)
        self.assertIn("possibly incomplete", report.text)
        self.assertIn("Sample allergy recorded", report.text)
        self.assertTrue(self.system.startTreatmentCourse("A1", "P1").allergyFlagged)

    def test_e1_bad_replicas_pause_planning(self):
        original = self.system.replicas["C1"]
        old = original.capturedAt - timedelta(hours=25)
        for copy in [None, replace(original, clientId="C2"), replace(original, capturedAt=old)]:
            with self.subTest(copy=copy):
                self.link()
                self.system.gateway.available = False
                self.system.replicas["C1"] = copy
                with self.assertRaisesRegex(RuleError, "Integration Lead"):
                    self.system.analyseAllergies("C1")
                with self.assertRaises(RuleError):
                    self.system.startTreatmentCourse("A1", "P1")
                self.assertIsNone(self.system.currentSnapshot)
                self.assertFalse(self.system.courses)

    def test_live_incomplete_history_is_labelled(self):
        self.link()
        histories = self.system.gateway.histories
        histories["C1"] = replace(histories["C1"], incomplete=True)
        self.assertTrue(self.system.analyseAllergies("C1"))
        snapshot = self.system.currentSnapshot
        self.assertEqual(snapshot.clientId, "C1")
        self.assertEqual(snapshot.records, histories["C1"].records)
        self.assertTrue(snapshot.incomplete)
        report = self.system.printMedicalHistory("C1", date.min, TODAY)
        self.assertIn("possibly incomplete", report.text)
        self.assertNotIn("Replica", report.text)
        self.assertFalse(self.system.log)

    def test_replica_age_boundaries(self):
        self.system.gateway.available = False
        for age in (self.system.maxAge, self.system.maxAge + timedelta(seconds=1),
                    timedelta(seconds=-1)):
            with self.subTest(age=age):
                self.link()
                self.system.replicas["C1"] = replace(
                    self.system.replicas["C1"], capturedAt=self.system.now - age)
                if age == self.system.maxAge:
                    self.assertTrue(self.system.analyseAllergies("C1"))
                    self.assertTrue(self.system.currentSnapshot.incomplete)
                else:
                    with self.assertRaisesRegex(RuleError, "Integration Lead"):
                        self.system.analyseAllergies("C1")
                    self.assertIsNone(self.system.currentSnapshot)

    def test_invalid_registration_does_not_create_a_record(self):
        self.system.verifyClient("A2", True, "NEW")
        with self.assertRaises(RuleError):
            self.system.registerClient("Wrong name", TODAY, "")
        with self.assertRaises(RuleError):
            self.system.registerClient("Alex Green", TODAY + timedelta(days=1), "")
        self.assertIsNone(self.system.appointments["A2"].clientId)
        self.assertEqual(len(self.system.clients), 2)

    def test_unknown_ids_are_reported_without_creating_a_course(self):
        with self.assertRaisesRegex(RuleError, "appointment"):
            self.system.findClientMatches("MISSING")
        with self.assertRaisesRegex(RuleError, "course"):
            self.system.estimateCost("MISSING")
        self.link()
        self.system.analyseAllergies("C1")
        self.system.printMedicalHistory("C1", date.min, TODAY)
        with self.assertRaisesRegex(RuleError, "practitioner"):
            self.system.startTreatmentCourse("A1", "MISSING")
        self.assertFalse(self.system.courses)
        self.assertIsNone(self.system.appointments["A1"].courseId)


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.system = sampleSystem()
        self.output = StringIO()

    def runDemo(self, *answers):
        with (patch("demo.sampleSystem", return_value=self.system),
              patch("builtins.input", side_effect=answers),
              redirect_stdout(self.output)):
            demo.main()

    def test_no_match_requires_confirmation_and_registration(self):
        self.system.appointments["A1"] = replace(
            self.system.appointments["A2"], appointmentId="A1")
        self.runDemo("y", "invalid", "2000-03-01", "", "", "")
        new = self.system.courses["T1"].client
        self.assertEqual(new.dateOfBirth, date(2000, 3, 1))
        self.assertEqual(new.id, self.system.appointments["A1"].clientId)
        self.assertFalse(self.system.courses["T1"].notifications)

    def test_confirm_second_match_uses_its_own_history(self):
        first = self.system.clients["C1"]
        self.system.clients["C2"] = replace(first, id="C2", dateOfBirth=date(1998, 5, 7))
        self.runDemo("unknown", "c2", "", "", "")
        self.assertIn("C1", self.output.getvalue())
        self.assertIn("C2", self.output.getvalue())
        course = self.system.courses["T1"]
        self.assertEqual(course.client.id, "C2")
        self.assertFalse(course.allergyFlagged)

    def test_unresolved_multiple_matches_stop_without_linking(self):
        self.system.clients["C2"] = replace(self.system.clients["C1"], id="C2")
        with self.assertRaises(RuleError):
            self.runDemo("")
        self.assertIsNone(self.system.appointments["A1"].clientId)
        self.assertFalse(self.system.courses)
        self.assertEqual(len(self.system.clients), 2)


class ReviewTests(unittest.TestCase):
    def start(self, system=None):
        system = system or sampleSystem()
        system.verifyClient("A1", True, "C1")
        system.linkAppointmentToClient("A1", "C1")
        system.analyseAllergies("C1")
        self.history = system.printMedicalHistory("C1", date.min, TODAY)
        self.plan = system.startTreatmentCourse("A1", "P1")
        self.plan.changeDuration(TODAY)
        self.plan.addItem(CheckUp("I", "Visit", Decimal("10")))
        self.plan.estimateCost()
        self.system = system

    def test_assistant_gets_confirmation(self):
        self.start()
        self.system.addTreatmentItem("T1", Operation("O", "Op", Decimal("50"), 2))
        self.assertEqual(self.plan.estimateCost(), Decimal("110"))
        self.system.agreeCost("T1", True)
        notice, = self.plan.notifications
        self.assertEqual(notice.recipients, ("sam@example.test", "lead@example.test",
                                             "assistant@example.test"))

    def test_matching_ignores_name_case(self):
        s = sampleSystem()
        s.appointments["A1"].requesterName = "sAM lEE"
        self.assertEqual(s.findClientMatches("A1"), [s.clients["C1"]])

    def test_decision_requires_boolean(self):
        self.start()
        for value in ("no", 1, 0, None):
            with self.assertRaises(RuleError):
                self.system.agreeCost("T1", value)
        self.assertEqual(self.plan.status, "PLANNED")
        self.assertFalse(self.plan.notifications)

    def test_cannot_cancel_active(self):
        self.start()
        self.system.agreeCost("T1", True)
        with self.assertRaises(RuleError):
            self.system.cancelTreatmentCourse("T1", "Stop")
        self.assertEqual(self.plan.status, "ACTIVE")
        self.assertIsNone(self.plan.cancellationReason)

    def test_notification_guard(self):
        self.start()
        with self.assertRaises(RuleError):
            self.system.sendNotification("T1", "Too early")
        self.assertFalse(self.plan.notifications)

    def test_cannot_acknowledge_after_planning(self):
        self.start()
        self.plan.cancel("Ended")
        with self.assertRaises(RuleError):
            self.plan.acknowledgeAllergies()
        self.assertFalse(self.plan.allergiesAcknowledged)

    def test_cannot_relink(self):
        s = sampleSystem(multiple=True)
        s.verifyClient("A1", True, "C1")
        s.linkAppointmentToClient("A1", "C1")
        with self.assertRaises(RuleError):
            s.verifyClient("A1", True, "C2")
        self.assertEqual(s.appointments["A1"].clientId, "C1")

    def test_known_allergy_without_history(self):
        s = sampleSystem()
        s.gateway.histories["C1"] = demo.MedicalHistory(())
        s.clients["C1"] = replace(s.clients["C1"], allergies=("Sample A",))
        self.start(s)
        self.assertEqual(self.history.text.count("Sample A"), 1)
        self.assertTrue(self.plan.allergyFlagged)
        with self.assertRaises(RuleError):
            self.plan.addItem(Medicine("M", "Pack", Decimal(1), "TABLET", Decimal(1)))

    def test_read_only_course(self):
        self.start()
        for field, value in (("client", self.system.clients["C2"]), ("startDate", date.min),
                             ("assistants", (self.plan.lead,)), ("lead", None),
                             ("notifications", []), ("courseId", "Z")):
            with self.assertRaises(AttributeError):
                setattr(self.plan, field, value)
        with self.assertRaises(AttributeError):
            self.plan.notifications.append("fake")
        self.system.agreeCost("T1", True)
        with self.assertRaises(AttributeError):
            self.plan.notifications[0].recipients = ()

    def test_direct_operation_allocates(self):
        self.start()
        self.plan.addItem(Operation("O", "Op", Decimal("10"), 1))
        self.assertEqual(self.plan.assistants, (self.system.practitioners["P2"],))
        self.assertIsNone(self.plan.estimatedCost)

    def test_invalid_inputs_preserve_quote(self):
        self.start()
        self.plan.acknowledgeAllergies()
        for units in (Decimal("NaN"), Decimal("Infinity"), 1.5, None):
            with self.assertRaises(RuleError):
                self.plan.addItem(Medicine("M", "Drug", Decimal(1), "OTHER", units))
        for action in (lambda: CheckUp("J", "Visit", 3.0), lambda: self.plan.cancel(None),
                       lambda: self.plan.changeDuration(None)):
            with self.assertRaises(RuleError):
                action()
        self.assertEqual(self.plan.estimatedCost, Decimal("10"))
        self.assertEqual(len(self.plan.items), 1)

    def test_duplicate_registration_stops(self):
        s = sampleSystem()
        c = s.clients["C1"]
        s.verifyClient("A1", True, "NEW")
        with self.assertRaisesRegex(RuleError, "duplicate"):
            s.registerClient(c.name, c.dateOfBirth, c.contact)
        self.assertEqual(len(s.clients), 2)
        self.assertIsNone(s.appointments["A1"].clientId)

    def menu(self, *commands):
        s = sampleSystem()
        log = StringIO()
        with (patch("demo.sampleSystem", return_value=s),
              patch("builtins.input", side_effect=["", "", *commands]),
              redirect_stdout(log)):
            demo.main(plan=True)
        self.output = log.getvalue()
        return s.courses["T1"]

    def test_menu_operation_policy_and_referral(self):
        plan = self.menu("visit", "operation", "refer", "policy", "POL1", "date",
                         "2026-12-08", "quote", "accept")
        self.assertEqual(plan.agreedCost, Decimal("286"))
        self.assertIn("assistant@example.test", self.output)

    def test_menu_prescription_and_revision(self):
        plan = self.menu("medicine", "2", "review", "y", "medicine", "2", "rx", "I1",
                         "date", "2026-12-08", "quote", "decline", "remove", "I2",
                         "accept", "quote", "accept")
        self.assertIn("Acknowledge", self.output)
        self.assertIn("current estimate", self.output)
        self.assertEqual(plan.agreedCost, Decimal("10"))

    def test_menu_bad_input_and_cancel(self):
        plan = self.menu("date", "oops", "quote", "cancel", " ", "cancel", "Stop")
        self.assertIn("calendar date", self.output)
        self.assertIn("Add an item", self.output)
        self.assertEqual(plan.cancellationReason, "Stop")
        self.assertFalse(plan.notifications)

    def test_interrupted_review_stops(self):
        s = sampleSystem()
        s.verifyClient("A1", True, "C1")
        s.linkAppointmentToClient("A1", "C1")
        s.analyseAllergies("C1")
        s.verifyClient("A2", True, "NEW")
        with self.assertRaises(RuleError):
            s.printMedicalHistory("C1", date.min, TODAY)
        self.assertIsNone(s.currentSnapshot)
        self.assertFalse(s.courses)


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.s = sampleSystem()

    def review(self):
        self.s.verifyClient("A1", True, "C1")
        self.s.linkAppointmentToClient("A1", "C1")
        self.s.analyseAllergies("C1")
        self.s.printMedicalHistory("C1", date.min, TODAY)

    def operation(self):
        self.review()
        plan = self.s.startTreatmentCourse("A1", "P1")
        plan.addItem(Operation("O", "Op", Decimal("50"), 2))
        return plan

    def test_contact_mismatch(self):
        self.s.appointments["A1"].requesterContact = "other@example.test"
        self.assertEqual(self.s.findClientMatches("A1"), [])

    def test_assistant_role(self):
        from course import Practitioner
        self.s.practitioners["P3"] = Practitioner("P3", "Pat", "p@example.test", "General")
        self.assertEqual([p.id for p in self.operation().assistants], ["P2"])

    def test_empty_assistant_contact(self):
        staff = self.s.practitioners
        staff["P2"] = replace(staff["P2"], contact="")
        plan = self.operation()
        self.assertEqual(plan.assistants, (staff["P2"],))
        plan.changeDuration(TODAY)
        plan.estimateCost()
        self.s.agreeCost("T1", True)
        self.assertEqual(plan.notifications[0].recipients,
                         ("sam@example.test", "lead@example.test"))

    def test_penny_boundary(self):
        from course import money
        self.assertEqual(money(Decimal("1.005")), Decimal("1.01"))

    def test_protected_warnings(self):
        self.review()
        with self.assertRaises(AttributeError):
            self.s.allergyWarnings.clear()
        with self.assertRaises(AttributeError):
            self.s.allergyWarnings = ()
        with self.assertRaises(AttributeError):
            self.s.currentSnapshot = None
        self.assertTrue(self.s.startTreatmentCourse("A1", "P1").allergyFlagged)

    def test_changed_link_blocks_print(self):
        self.review()
        self.s.appointments["A1"].clientId = "C2"
        with self.assertRaises(RuleError):
            self.s.printMedicalHistory("C2", date.min, TODAY)

    def test_changed_link_blocks_start(self):
        self.review()
        self.s.appointments["A1"].clientId = "C2"
        with self.assertRaises(RuleError):
            self.s.startTreatmentCourse("A1", "P1")
        self.assertFalse(self.s.courses)

    def test_history_groups_and_dates(self):
        rows = (demo.MedicalRecord(TODAY, "Review", "Last"),
                demo.MedicalRecord(date(2025, 4, 3), "Review", "First"),
                demo.MedicalRecord(TODAY, "Check", "Other"),
                demo.MedicalRecord(date(2025, 4, 2), "Review", "Outside"))
        doc = demo.MedicalHistory(rows).print(date(2025, 4, 3), TODAY)
        self.assertEqual(doc.text.splitlines(), [
            "Check / 2026", "  2026-12-01: Other", "Review / 2025",
            "  2025-04-03: First", "Review / 2026", "  2026-12-01: Last"])

    def test_shared_practitioner_address(self):
        staff = self.s.practitioners
        staff["P2"] = replace(staff["P2"], contact=staff["P1"].contact)
        plan = self.operation()
        self.assertEqual(plan.assistants, (staff["P2"],))
        plan.changeDuration(TODAY)
        plan.estimateCost()
        self.s.agreeCost(plan.courseId, True)
        self.assertEqual(len(plan.notifications), 1)
        self.assertEqual(plan.notifications[0].recipients,
                         ("sam@example.test", "lead@example.test"))
