"""UC1 application facade and medical history Bridge. All stores are in memory."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from course import Client, RuleError, TreatmentCourse, validDay


@dataclass
class Appointment:
    appointmentId: str
    requesterName: str
    requesterContact: str
    day: date
    clientId: str | None = None
    courseId: str | None = None


@dataclass(frozen=True)
class MedicalRecord:
    day: date
    category: str
    notes: str
    warning: str = ""


@dataclass(frozen=True)
class HistorySnapshot:
    clientId: str
    records: tuple[MedicalRecord, ...]
    capturedAt: datetime
    incomplete: bool = False
    sourceName: str = "Live history"


@dataclass(frozen=True)
class Document:
    title: str
    text: str


@dataclass(frozen=True)
class MedicalHistory:
    records: tuple[MedicalRecord, ...]
    incomplete: bool = False

    def getRecords(self, start, end):
        if validDay(start) > validDay(end):
            raise RuleError("Invalid report dates.")
        return [r for r in self.records if start <= r.day <= end]

    def print(self, start, end, sourceName="History"):
        lines = []
        if self.incomplete:
            lines.append(f"{sourceName}: possibly incomplete.")
        records = self.getRecords(start, end)
        previous = None
        for record in sorted(records, key=lambda r: (r.category, r.day)):
            group = (record.category, record.day.year)
            if group != previous:
                lines.append(f"{record.category} / {record.day.year}")
                previous = group
            lines.append(f"  {record.day}: {record.notes}")
        if not records:
            lines.append("No records in this period.")
        return Document("Medical history", "\n".join(lines))


class EDMSGateway:
    def __init__(self):
        self.available = True
        self.histories = {}

    def fetchHistory(self, clientId):
        """Read the records and completeness flag together."""
        if not self.available or clientId not in self.histories:
            raise ConnectionError("Live history unavailable.")
        return self.histories[clientId]

    def fetchRecords(self, clientId):
        return self.fetchHistory(clientId).records


class HistorySource(ABC):
    @abstractmethod
    def read(self, clientId):
        """Return a snapshot from this source."""


class LiveHistorySource(HistorySource):
    def __init__(self, gateway, now):
        self.gateway = gateway
        self.now = now

    def read(self, clientId):
        history = self.gateway.fetchHistory(clientId)
        return HistorySnapshot(clientId, history.records, self.now, history.incomplete)


class ReplicatedHistorySource(HistorySource):
    def __init__(self, copies, now, maxAge):
        self.copies = copies
        self.now = now
        self.maxAge = maxAge

    def read(self, clientId):
        copy = self.copies.get(clientId)
        if copy is None or copy.clientId != clientId:
            raise RuleError("Missing or mismatched replica.")
        if not timedelta(0) <= self.now - copy.capturedAt <= self.maxAge:
            raise RuleError("Replica outside the allowed age range.")
        return replace(copy, incomplete=True, sourceName="Replica")


class MedicalHistoryReview:
    def __init__(self, source):
        self.source = source

    def historyFor(self, clientId):
        return self.source.read(clientId)


class AllergyReview(MedicalHistoryReview):
    def analyseAllergies(self, snapshot, knownAllergies):
        # Use explicit warning fields in the sample data.
        flags = [r.warning for r in snapshot.records if r.warning]
        return list(dict.fromkeys([*knownAllergies, *flags]))


class GroupedHistoryReport(MedicalHistoryReview):
    def printMedicalHistory(self, snapshot, start, end):
        history = MedicalHistory(snapshot.records, snapshot.incomplete)
        return history.print(start, end, snapshot.sourceName)


class LHMSystem:
    """One practitioner works on one appointment at a time in this demo."""

    def __init__(self, now, maxAge=timedelta(hours=24)):
        self.now = now
        self.maxAge = maxAge  # Illustrative test threshold, configurable.
        self.appointments = {}
        self.clients = {}
        self.practitioners = {}
        self.courses = {}
        self.policies = {}
        self.hospitals = {}
        self.gateway = EDMSGateway()
        self.replicas = {}
        self.log = []
        self._resetReview()

    @property
    def currentSnapshot(self):
        return self._snapshot

    @property
    def allergyWarnings(self):
        return self._warnings

    def _resetReview(self):
        self._appointment = None
        self._confirmed = None
        self._snapshot = None
        self._warnings = ()
        self._printed = False
        self._selectSource(LiveHistorySource(self.gateway, self.now))

    def _selectSource(self, source):
        self.review = AllergyReview(source)
        self.report = GroupedHistoryReport(source)

    @staticmethod
    def _lookup(records, key, kind):
        try:
            return records[key]
        except (KeyError, TypeError):
            raise RuleError(f"Unknown {kind} ID: {key!r}.") from None

    def _course(self, courseId):
        return self._lookup(self.courses, courseId, "course")

    def getAppointment(self, appointmentId):
        return self._lookup(self.appointments, appointmentId, "appointment")

    def findClientMatches(self, appointmentId):
        appt = self.getAppointment(appointmentId)
        return [c for c in self.clients.values()
                if c.name.casefold() == appt.requesterName.casefold()
                and c.contact == appt.requesterContact]

    def verifyClient(self, appointmentId, verified, decision):
        """Record the practitioner's decision: a candidate ID, NEW or unresolved."""
        self._resetReview()
        appt = self.getAppointment(appointmentId)
        if appt.courseId:
            raise RuleError("This appointment already has a course.")
        candidates = self.findClientMatches(appointmentId)
        valid = decision == "NEW" or any(c.id == decision for c in candidates)
        if verified is not True or not valid:
            raise RuleError("2c: identity or ownership unresolved. Stop.")
        if appt.clientId and appt.clientId != decision:
            raise RuleError("Appointment already linked to another record.")
        self._appointment = appt
        self._confirmed = decision

    def registerClient(self, name, dateOfBirth, contact):
        appt = self._appointment
        if self._confirmed != "NEW" or not appt:
            raise RuleError("Confirm identity and absence of an existing record.")
        if (name, contact) != (appt.requesterName, appt.requesterContact):
            raise RuleError("Registration does not match the appointment.")
        if validDay(dateOfBirth) > self.now.date():
            raise RuleError("A valid date of birth is required.")
        matches = self.findClientMatches(appt.appointmentId)
        if any(c.dateOfBirth == dateOfBirth for c in matches):
            raise RuleError("Possible duplicate. Check the matching record first.")
        number = len(self.clients) + 1
        while f"C{number}" in self.clients:
            number += 1
        client = Client(f"C{number}", name, contact, dateOfBirth)
        self.clients[client.id] = client
        self.gateway.histories[client.id] = MedicalHistory(())
        self._confirmed = client.id
        return client

    def linkAppointmentToClient(self, appointmentId, clientId):
        appt = self.getAppointment(appointmentId)
        if appt is not self._appointment or clientId != self._confirmed:
            raise RuleError("Verify this client and appointment first.")
        if clientId not in self.clients:
            raise RuleError("Register the client first.")
        appt.clientId = clientId

    def _checkLink(self, clientId):
        appt = self._appointment
        if (not appt or not clientId or clientId != self._confirmed
                or appt.clientId != clientId
                or (self._snapshot is not None and self._snapshot.clientId != clientId)):
            raise RuleError("A linked, verified client is required.")

    def analyseAllergies(self, clientId):
        self._checkLink(clientId)
        if self.currentSnapshot is None:
            try:
                self._snapshot = self.review.historyFor(clientId)
            except ConnectionError:
                self.log.append("E1: live read failed. Trying replica.")
                source = ReplicatedHistorySource(self.replicas, self.now, self.maxAge)
                self._selectSource(source)
                try:
                    self._snapshot = self.review.historyFor(clientId)
                except RuleError as error:
                    self.log.append(f"{error} Paused. Escalate to Integration Lead.")
                    self._resetReview()
                    raise RuleError(self.log[-1]) from error
        known = self._lookup(self.clients, clientId, "client").allergies
        self._warnings = tuple(self.review.analyseAllergies(self.currentSnapshot, known))
        return list(self._warnings)

    def printMedicalHistory(self, clientId, start, end):
        self._checkLink(clientId)
        if self.currentSnapshot is None:
            raise RuleError("Review history first.")
        document = self.report.printMedicalHistory(self.currentSnapshot, start, end)
        if self.allergyWarnings:
            notes = ["Warning: " + text for text in self.allergyWarnings]
            document = replace(document, text="\n".join([document.text, *notes]))
        self._printed = True
        return document

    def startTreatmentCourse(self, appointmentId, contactPractitionerId):
        appt = self.getAppointment(appointmentId)
        if (appt is not self._appointment or not self._printed
                or self._snapshot is None or appt.courseId):
            raise RuleError("Verify, review and print for this appointment first.")
        self._checkLink(appt.clientId)
        lead = self._lookup(self.practitioners, contactPractitionerId, "practitioner")
        client = self._lookup(self.clients, appt.clientId, "client")
        courseId = f"T{len(self.courses) + 1}"
        course = TreatmentCourse(courseId, client, lead, appt.day,
                                 bool(self.allergyWarnings), self.practitioners.values())
        self.courses[courseId] = course
        appt.courseId = courseId
        self._resetReview()
        return course

    def acknowledgeAllergies(self, courseId):
        self._course(courseId).acknowledgeAllergies()

    def addTreatmentItem(self, courseId, item):
        self._course(courseId).addItem(item)

    def removeTreatmentItem(self, courseId, itemId):
        self._course(courseId).removeItem(itemId)

    def allocateAssistants(self, courseId):
        return self._course(courseId).allocateAssistants()

    def referClient(self, courseId, hospitalId, charge):
        course = self._course(courseId)
        hospital = self._lookup(self.hospitals, hospitalId, "hospital")
        return course.addReferral(hospital, charge)

    def changeDuration(self, courseId, newEnd):
        self._course(courseId).changeDuration(newEnd)

    def applyInsurance(self, courseId, policyNo):
        course = self._course(courseId)
        policy = self._lookup(self.policies, policyNo, "policy")
        course.applyInsurance(policy)

    def estimateCost(self, courseId):
        return self._course(courseId).estimateCost()

    def agreeCost(self, courseId, agreed):
        course = self._course(courseId)
        status = course.agree(agreed)
        if status == "ACTIVE" and course.client.contact:
            self.sendNotification(courseId, f"Course {courseId} activated.")
        return status

    def sendNotification(self, courseId, message):
        self._course(courseId).createNotification(message)

    def cancelTreatmentCourse(self, courseId, reason):
        self._course(courseId).cancel(reason)
        self.log.append(f"{courseId} cancelled: {reason}")
