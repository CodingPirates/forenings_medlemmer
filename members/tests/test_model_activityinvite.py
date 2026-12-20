from datetime import datetime, timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, TestCase

from members.middleware.waiting_list_log_middleware import WaitingListLogMiddleware
from members.models.activityinvite import ActivityInvite
from members.models.emailtemplate import EmailTemplate
from members.models.waitinglist import WaitingList

from .factories import (
    ActivityFactory,
    DepartmentFactory,
    PersonFactory,
    UnionFactory,
)


class TestModelActivityInvite(TestCase):
    def setUp(self):
        union = UnionFactory()
        self.department = DepartmentFactory(union=union)
        self.other_department = DepartmentFactory(union=union)
        self.activity = ActivityFactory(
            department=self.department,
            start_date=datetime.now(),
            end_date=datetime.now() + timedelta(days=365),
        )
        self.person = PersonFactory()
        EmailTemplate.objects.create(
            idname="ACT_INVITE",
            name="Aktivitetsinvitation",
            description="Invitation til aktivitet",
            from_address="from@example.com",
            subject="Invitation",
        )

    def add_waiting_lists(self):
        activity_waiting_list = WaitingList.objects.create(
            person=self.person,
            department=self.department,
            on_waiting_list_since=datetime.now() - timedelta(days=1),
        )
        other_waiting_list = WaitingList.objects.create(
            person=self.person,
            department=self.other_department,
            on_waiting_list_since=datetime.now() - timedelta(days=1),
        )
        return activity_waiting_list, other_waiting_list

    def test_save_removes_only_activity_department_waiting_list(self):
        activity_waiting_list, other_waiting_list = self.add_waiting_lists()
        actor = PersonFactory()
        request = RequestFactory().post("/")
        request.user = actor.user

        WaitingListLogMiddleware(
            lambda request: ActivityInvite.objects.create(
                activity=self.activity, person=self.person
            )
        )(request)

        self.assertFalse(
            WaitingList.objects.filter(pk=activity_waiting_list.pk).exists()
        )
        self.assertTrue(WaitingList.objects.filter(pk=other_waiting_list.pk).exists())
        log = LogEntry.objects.get(
            content_type=ContentType.objects.get_for_model(self.person),
            object_id=str(self.person.pk),
        )
        self.assertEqual(log.user_id, actor.user_id)
        self.assertIn("Fjernet fra venteliste", log.change_message)
        self.assertIn(
            f"Afdeling {self.department.name} (id:{self.department.pk})",
            log.change_message,
        )
        self.assertIn(
            f"Årsag: invitation til aktivitet {self.activity.name} "
            f"(id:{self.activity.pk})",
            log.change_message,
        )

    def test_invitation_reason_does_not_apply_to_later_removals(self):
        _, other_waiting_list = self.add_waiting_lists()
        actor = PersonFactory()
        request = RequestFactory().post("/")
        request.user = actor.user

        def invite_then_remove(request):
            ActivityInvite.objects.create(activity=self.activity, person=self.person)
            other_waiting_list.delete()

        WaitingListLogMiddleware(invite_then_remove)(request)
        logs = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self.person),
            object_id=str(self.person.pk),
        ).order_by("action_time", "pk")
        self.assertEqual(logs.count(), 2)
        self.assertIn("Årsag: invitation", logs[0].change_message)
        self.assertNotIn("Årsag:", logs[1].change_message)

    def test_save_keeps_waiting_list_when_removal_is_disabled(self):
        self.activity.remove_from_waiting_list_on_invite = False
        self.activity.save()
        activity_waiting_list, other_waiting_list = self.add_waiting_lists()

        ActivityInvite.objects.create(activity=self.activity, person=self.person)

        self.assertTrue(
            WaitingList.objects.filter(pk=activity_waiting_list.pk).exists()
        )
        self.assertTrue(WaitingList.objects.filter(pk=other_waiting_list.pk).exists())


#             activity=self.activity,
#             person=self.person
#         )
#         self.invite.clean()
