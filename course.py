"""UC1 domain model. Sample fees are in GBP. No payments are taken."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException, ROUND_HALF_UP


class RuleError(ValueError):
    """The requested action would break a course rule."""


def money(amount):
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0:
        raise RuleError("Use a finite, non-negative Decimal amount.")
    try:
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except DecimalException as error:
        raise RuleError("Amount outside the supported range.") from error


def validDay(day):
    if type(day) is not date:
        raise RuleError("A calendar date is required.")
    return day


def hasText(value):
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    contact: str


@dataclass(frozen=True)
class Client(Person):
    dateOfBirth: date
    allergies: tuple[str, ...] = ()


@dataclass(frozen=True)
class Practitioner(Person):
    speciality: str
    unavailableDates: tuple[date, ...] = ()

    def isAvailable(self, day):
        return day not in self.unavailableDates


@dataclass(frozen=True)
class Surgeon(Practitioner):
    operatingLicenceNo: str = ""


@dataclass(frozen=True)
class Consultant(Practitioner):
    consultationFee: Decimal = Decimal("30")


@dataclass(frozen=True)
class TreatmentItem(ABC):
    itemId: str
    description: str
    baseFee: Decimal

    def __post_init__(self):
        if not hasText(self.itemId) or not hasText(self.description):
            raise RuleError("An item needs an ID and description.")
        money(self.baseFee)

    @abstractmethod
    def getCost(self):
        """Return this item's charge in GBP."""

    def getCategory(self):
        return self.category


@dataclass(frozen=True)
class Consultation(TreatmentItem):
    durationMinutes: int
    category = "CONSULTATION"

    def getCost(self):
        if type(self.durationMinutes) is not int or self.durationMinutes <= 0:
            raise RuleError("Duration must be positive.")
        # The example tariff is a fee per 30 minutes.
        return money(self.baseFee * self.durationMinutes / 30)


@dataclass(frozen=True)
class Operation(TreatmentItem):
    complexity: int
    category = "OPERATION"

    def getCost(self):
        if type(self.complexity) is not int or self.complexity < 1:
            raise RuleError("Invalid complexity.")
        return money(self.baseFee * self.complexity)


@dataclass(frozen=True)
class Medicine(TreatmentItem):
    medicineType: str
    dosage: Decimal
    category = "MEDICINE"

    def getCost(self):
        # The A1 dosage factor represents billable units, never a clinical dose.
        if (not isinstance(self.dosage, Decimal) or not self.dosage.is_finite()
                or self.dosage <= 0):
            raise RuleError("Invalid quantity.")
        return money(self.baseFee * self.dosage)


class FixedFeeItem(TreatmentItem):
    def getCost(self):
        return money(self.baseFee)


class CheckUp(FixedFeeItem):
    category = "CHECK_UP"


class Vaccination(FixedFeeItem):
    category = "VACCINATION"


class ClinicalReport(FixedFeeItem):
    category = "CLINICAL_REPORT"


@dataclass(frozen=True)
class Prescription(FixedFeeItem):
    medicineIds: tuple[str, ...]
    category = "PRESCRIPTION"


@dataclass(frozen=True)
class RepeatPrescription(Prescription):
    repeatIntervalDays: int = 28


@dataclass(frozen=True)
class InsurancePolicy:
    policyNo: str
    holder: Client
    surchargeByCategory: tuple
    surchargeByMedicineType: tuple = ()

    def covers(self, item):
        return (item.getCategory() in dict(self.surchargeByCategory) or
                (isinstance(item, Medicine) and
                 item.medicineType in dict(self.surchargeByMedicineType)))

    def calculateSurcharge(self, item):
        if not self.covers(item):
            return Decimal("0.00")
        rate = dict(self.surchargeByCategory).get(item.getCategory(), Decimal(0))
        if isinstance(item, Medicine):
            extra = dict(self.surchargeByMedicineType)
            rate += extra.get(item.medicineType, Decimal(0))
        return money(item.getCost() * rate)


@dataclass(frozen=True)
class ExternalHospital:
    hospitalId: str
    name: str


@dataclass(frozen=True)
class Referral:
    hospital: ExternalHospital
    providerCharge: Decimal


@dataclass(frozen=True)
class Notification:
    message: str
    recipients: tuple[str, ...]
    sentAt: datetime


class TreatmentCourse:
    def __init__(self, courseId, client, lead, startDate, allergyFlagged, roster=()):
        if not isinstance(client, Client) or not isinstance(lead, Practitioner):
            raise RuleError("A client and lead practitioner are required.")
        self._courseId = courseId
        self._client = client
        self._lead = lead
        self._startDate = validDay(startDate)
        self._roster = roster
        self._allergyFlagged = allergyFlagged
        self._allergiesAcknowledged = False
        self._status = "PLANNED"
        self._items = []
        self._referrals = []
        self._estimatedCost = None
        self._agreedCost = None
        self._plannedEndDate = None
        self._coveringPolicy = None
        self._assistants = ()
        self._notifications = []
        self._cancellationReason = None

    @property
    def courseId(self):
        return self._courseId

    @property
    def client(self):
        return self._client

    @property
    def lead(self):
        return self._lead

    @property
    def startDate(self):
        return self._startDate

    @property
    def assistants(self):
        return self._assistants

    @property
    def referrals(self):
        return tuple(self._referrals)

    @property
    def notifications(self):
        return tuple(self._notifications)

    @property
    def cancellationReason(self):
        return self._cancellationReason

    @property
    def status(self):
        return self._status

    @property
    def allergyFlagged(self):
        return self._allergyFlagged

    @property
    def allergiesAcknowledged(self):
        return self._allergiesAcknowledged

    @property
    def items(self):
        return tuple(self._items)

    @property
    def estimatedCost(self):
        return self._estimatedCost

    @property
    def agreedCost(self):
        return self._agreedCost

    @property
    def plannedEndDate(self):
        return self._plannedEndDate

    @property
    def coveringPolicy(self):
        return self._coveringPolicy

    def requirePlanning(self):
        if self.status != "PLANNED":
            raise RuleError("Planning has ended.")

    def acknowledgeAllergies(self):
        self.requirePlanning()
        self._allergiesAcknowledged = True

    def allocateAssistants(self):
        self.requirePlanning()
        team = []
        if any(isinstance(i, Operation) for i in self._items):
            team = [p for p in self._roster
                    if isinstance(p, (Consultant, Surgeon)) and p.id != self.lead.id
                    and p.speciality == self.lead.speciality and p.isAvailable(self.startDate)]
        self._assistants = tuple(team)
        return team

    def addItem(self, item):
        self.requirePlanning()
        if not isinstance(item, TreatmentItem):
            raise RuleError("A treatment item is required.")
        if any(old.itemId == item.itemId for old in self.items):
            raise RuleError("Item ID already used in this course.")
        if isinstance(item, (Medicine, Prescription)):
            if self.allergyFlagged and not self.allergiesAcknowledged:
                raise RuleError("Acknowledge the warnings first.")
        if isinstance(item, Prescription):
            drugs = {i.itemId for i in self.items if isinstance(i, Medicine)}
            if (not isinstance(item.medicineIds, tuple) or not item.medicineIds
                    or any(not hasText(i) or i not in drugs for i in item.medicineIds)):
                raise RuleError("Choose medicines on the same course.")
        item.getCost()  # Validate before changing either the list or the quote.
        self._items.append(item)
        if isinstance(item, Operation):
            self.allocateAssistants()
        self._estimatedCost = None

    def removeItem(self, itemId):
        self.requirePlanning()
        if not any(item.itemId == itemId for item in self.items):
            raise RuleError("Unknown item.")
        for item in self.items:
            if isinstance(item, Prescription) and itemId in item.medicineIds:
                raise RuleError("Remove the associated prescription first.")
        self._items = [i for i in self.items if i.itemId != itemId]
        self.allocateAssistants()
        self._estimatedCost = None

    def changeDuration(self, newEnd):
        self.requirePlanning()
        if validDay(newEnd) < self.startDate:
            raise RuleError("End date precedes start date.")
        if newEnd != self.plannedEndDate:
            self._plannedEndDate = newEnd
            self._estimatedCost = None

    def addReferral(self, hospital, charge):
        self.requirePlanning()
        if not isinstance(hospital, ExternalHospital):
            raise RuleError("Select a hospital.")
        referral = Referral(hospital, money(charge))
        self._referrals.append(referral)
        self._estimatedCost = None
        return referral

    def applyInsurance(self, policy):
        self.requirePlanning()
        if not isinstance(policy, InsurancePolicy) or policy.holder.id != self.client.id:
            raise RuleError("Wrong policy holder.")
        if self.coveringPolicy != policy:
            self._coveringPolicy = policy
            self._estimatedCost = None

    def estimateCost(self):
        self.requirePlanning()
        if not self.items:
            raise RuleError("Add an item before requesting an estimate.")
        total = sum(item.getCost() for item in self.items)
        total += sum(ref.providerCharge for ref in self._referrals)
        if self.coveringPolicy:
            for item in self.items:
                total += self.coveringPolicy.calculateSurcharge(item)
        self._estimatedCost = money(total)
        return self.estimatedCost

    def agree(self, agreed):
        self.requirePlanning()
        if type(agreed) is not bool:
            raise RuleError("A yes or no decision is required.")
        if self.estimatedCost is None or not self.items:
            raise RuleError("Present a current estimate first.")
        if agreed:
            if self.plannedEndDate is None:
                raise RuleError("Set the planned end date first.")
            self._agreedCost = self.estimatedCost
            self._status = "ACTIVE"
        return self.status

    def cancel(self, reason):
        self.requirePlanning()
        if not hasText(reason):
            raise RuleError("Provide a cancellation reason.")
        self._cancellationReason = reason
        self._status = "CANCELLED"

    def createNotification(self, message):
        if self.status != "ACTIVE" or not self.client.contact:
            raise RuleError("Confirmation needs activation and client contact.")
        people = (self.client, self.lead, *self.assistants)
        recipients = tuple(dict.fromkeys(p.contact for p in people if p.contact))
        # One immutable receipt simulates dispatch. No external email is sent.
        notice = Notification(message, recipients, datetime.now(timezone.utc))
        self._notifications.append(notice)
        return notice
