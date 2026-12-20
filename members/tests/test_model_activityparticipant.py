from datetime import datetime, timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, TestCase
from django.utils import timezone

from members.middleware.waiting_list_log_middleware import WaitingListLogMiddleware
from members.models.activityparticipant import ActivityParticipant
from members.models.person import Person
from members.models.waitinglist import WaitingList

from .factories import (
    ActivityFactory,
    ActivityParticipantFactory,
    DepartmentFactory,
    FamilyFactory,
    PersonFactory,
    UnionFactory,
)


class TestModelActivityParticipant(TestCase):
    # ToDo: Maybe test payment
    def setUp(self):
        self.union = UnionFactory()
        self.department = DepartmentFactory(union=self.union)
        self.other_department = DepartmentFactory(union=self.union)

        self.activity = ActivityFactory(
            start_date=datetime.now(),
            end_date=datetime.now()
            + timedelta(days=365),  # Has to be long enough to be a season
            department=self.department,
        )
        self.activity.save()
        self.assertTrue(self.activity.is_season())  # If this fail increase the end_date

        self.family = FamilyFactory()
        self.family.save()

        self.person = Person(family=self.family)
        self.person.save()

        waitinglist = WaitingList(
            person=self.person,
            department=self.department,
            on_waiting_list_since=datetime.now() - timedelta(days=1),
        )
        waitinglist.save()
        self.waitinglist_id = waitinglist.id

        other_waitinglist = WaitingList(
            person=self.person,
            department=self.other_department,
            on_waiting_list_since=datetime.now() - timedelta(days=1),
        )
        other_waitinglist.save()
        self.other_waitinglist_id = other_waitinglist.id

    def test_save_waiting_list(self):
        actor = PersonFactory()
        request = RequestFactory().post("/")
        request.user = actor.user
        self.participant = ActivityParticipant(
            note="test_save_waiting_list", activity=self.activity, person=self.person
        )
        WaitingListLogMiddleware(lambda request: self.participant.save())(request)
        self.assertFalse(WaitingList.objects.filter(pk=self.waitinglist_id).exists())
        self.assertFalse(
            WaitingList.objects.filter(pk=self.other_waitinglist_id).exists()
        )
        logs = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self.person),
            object_id=str(self.person.pk),
        )
        self.assertEqual(logs.count(), 2)
        self.assertEqual(set(logs.values_list("user_id", flat=True)), {actor.user_id})
        for log in logs:
            self.assertIn(
                f"Årsag: tilmelding til aktivitet {self.activity.name} "
                f"(id:{self.activity.pk})",
                log.change_message,
            )
        for department in (self.department, self.other_department):
            self.assertTrue(
                any(
                    f"Afdeling {department.name} (id:{department.pk})"
                    in log.change_message
                    for log in logs
                )
            )

    def test_save_keeps_waiting_lists_when_removal_is_disabled(self):
        self.activity.remove_from_waiting_lists_on_signup = False
        self.activity.save()

        ActivityParticipant.objects.create(activity=self.activity, person=self.person)

        self.assertTrue(WaitingList.objects.filter(pk=self.waitinglist_id).exists())
        self.assertTrue(
            WaitingList.objects.filter(pk=self.other_waitinglist_id).exists()
        )

    def test_utc_to_local_ymdhm(self):
        # test of : Get local current timestamp (t1_local) and convert to utc (t1_utc)
        # then call the utc_to_local_ymdhm(t1_utc) and check it's as expected local time
        ap = ActivityParticipantFactory()
        ymdhm = "%Y-%m-%d %H:%M"
        time_input_utc = timezone.now()
        time_expected_local = timezone.localtime(time_input_utc).strftime(ymdhm)
        time_result_local = ap.utc_to_local_ymdhm(time_input_utc)
        self.assertEqual(time_result_local, time_expected_local)
