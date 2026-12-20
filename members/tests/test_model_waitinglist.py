from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from members.middleware.waiting_list_log_middleware import WaitingListLogMiddleware
from members.models.emailtemplate import EmailTemplate
from members.models.waitinglist import WaitingList
from members.tests.factories import (
    WaitingListFactory,
    DepartmentFactory,
    PersonFactory,
)
from members.tests.factories.factory_helpers import TIMEZONE
from freezegun import freeze_time
from datetime import datetime, timedelta
import faker


class TestModelWaitinglist(TestCase):
    def person_history(self, person):
        return LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(person),
            object_id=str(person.pk),
        ).order_by("action_time", "pk")

    def run_as_user(self, user, callback):
        request = RequestFactory().get("/")
        request.user = user
        return WaitingListLogMiddleware(lambda request: callback())(request)

    def test_family_subscription_changes_are_logged(self):
        parent = PersonFactory()
        child = PersonFactory(family=parent.family, user=None)
        department = DepartmentFactory()
        self.client.force_login(parent.user)

        with freeze_time("2026-10-12 10:30:00"):
            timestamp = timezone.now()
            for action in ("subscribe", "unsubscribe"):
                response = self.client.get(
                    reverse(
                        "waiting_list_subscription",
                        args=[child.pk, department.pk, action],
                    )
                )
                self.assertEqual(response.status_code, 302)

        logs = list(self.person_history(child))
        self.assertEqual(len(logs), 2)
        for log, action, reason in zip(
            logs,
            ("Tilføjet til", "Fjernet fra"),
            ("", ", Årsag: fravalgt på familiens ventelisteside"),
        ):
            self.assertEqual(log.user_id, parent.user_id)
            self.assertEqual(log.action_time, timestamp)
            self.assertEqual(log.action_flag, CHANGE)
            self.assertEqual(
                log.change_message,
                f"{action} venteliste: Person {child.name} (id:{child.pk}), "
                f"Afdeling {department.name} (id:{department.pk}){reason}",
            )

    def test_admin_waiting_list_action_logs_removal_reason(self):
        admin_person = PersonFactory(user__is_staff=True, user__is_superuser=True)
        person = PersonFactory(user=None)
        entry = WaitingListFactory(person=person)
        EmailTemplate.objects.create(
            idname="WAITING_LIST_DEL",
            name="Fjern fra venteliste",
            description="Fjern fra venteliste",
            from_address="from@example.com",
            subject="Fjern fra venteliste",
        )
        self.client.force_login(admin_person.user)
        response = self.client.post(
            reverse("admin:members_waitinglist_changelist"),
            {
                "action": "delete_many_from_department_waitinglist_action",
                "_selected_action": [entry.pk],
                "department": entry.department_id,
                "confirmation": "1",
                "email_text": "Afdelingen lukker",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(WaitingList.objects.filter(pk=entry.pk).exists())
        log = self.person_history(person).get()
        self.assertEqual(log.user_id, admin_person.user_id)
        self.assertEqual(
            log.change_message,
            f"Fjernet fra venteliste: Person {person.name} (id:{person.pk}), "
            f"Afdeling {entry.department.name} (id:{entry.department_id}), "
            "Årsag: fjernet via ventelistehandling i admin",
        )

    def test_admin_addition_and_deletion_are_logged_in_person_history(self):
        admin_person = PersonFactory(user__is_staff=True, user__is_superuser=True)
        person = PersonFactory(user=None)
        department = DepartmentFactory()
        self.client.force_login(admin_person.user)
        response = self.client.post(
            reverse("admin:members_waitinglist_add"),
            {
                "person": person.pk,
                "department": department.pk,
                "on_waiting_list_since_0": "2026-01-01",
                "on_waiting_list_since_1": "12:00:00",
                "added_at_0": "2026-01-01",
                "added_at_1": "12:00:00",
                "_save": "Gem",
            },
        )
        self.assertEqual(response.status_code, 302)
        entry = WaitingList.objects.get(person=person, department=department)
        response = self.client.post(
            reverse("admin:members_waitinglist_delete", args=[entry.pk]),
            {"post": "yes"},
        )
        self.assertEqual(response.status_code, 302)
        logs = list(self.person_history(person))
        self.assertEqual(len(logs), 2)
        self.assertEqual([log.user_id for log in logs], [admin_person.user_id] * 2)
        self.assertIn("Tilføjet til venteliste", logs[0].change_message)
        self.assertIn("Fjernet fra venteliste", logs[1].change_message)

    def test_queryset_deletion_logs_each_person_and_department(self):
        person = PersonFactory()
        entries = [WaitingListFactory(person=person) for _ in range(2)]

        self.run_as_user(
            person.user, lambda: WaitingList.objects.filter(person=person).delete()
        )
        logs = list(self.person_history(person))
        self.assertEqual(len(logs), 2)
        for entry in entries:
            self.assertTrue(
                any(
                    f"Afdeling {entry.department.name} (id:{entry.department_id})"
                    in log.change_message
                    and log.user_id == person.user_id
                    for log in logs
                )
            )

    def test_rolled_back_changes_are_not_logged(self):
        person = PersonFactory()
        department = DepartmentFactory()

        def rolled_back_addition():
            with transaction.atomic():
                WaitingList.objects.create(person=person, department=department)
                raise ValueError("rollback")

        with self.assertRaisesMessage(ValueError, "rollback"):
            self.run_as_user(person.user, rolled_back_addition)
        self.assertFalse(self.person_history(person).exists())
        self.assertFalse(WaitingList.objects.filter(person=person).exists())

    def test_admin_reassigning_waiting_list_logs_old_and_new_person(self):
        entry = WaitingListFactory()
        old_person = entry.person
        new_person = PersonFactory()
        old_department = entry.department
        new_department = DepartmentFactory()

        def reassign():
            entry.person = new_person
            entry.department = new_department
            entry.save()

        self.run_as_user(old_person.user, reassign)
        old_log = self.person_history(old_person).get()
        new_log = self.person_history(new_person).get()
        self.assertEqual(old_log.user_id, old_person.user_id)
        self.assertEqual(new_log.user_id, old_person.user_id)
        self.assertIn(
            f"Fjernet fra venteliste: Person {old_person.name} (id:{old_person.pk})",
            old_log.change_message,
        )
        self.assertIn(
            f"Afdeling {old_department.name} (id:{old_department.pk})",
            old_log.change_message,
        )
        self.assertIn(
            f"Tilføjet til venteliste: Person {new_person.name} (id:{new_person.pk})",
            new_log.change_message,
        )
        self.assertIn(
            f"Afdeling {new_department.name} (id:{new_department.pk})",
            new_log.change_message,
        )

    def test_partial_update_logs_only_persisted_relationship_changes(self):
        entry = WaitingListFactory()
        original_person = entry.person
        original_department = entry.department
        other_person = PersonFactory()
        other_department = DepartmentFactory()

        def partial_update():
            entry.person = other_person
            entry.department = other_department
            entry.save(update_fields=["person"])

        self.run_as_user(original_person.user, partial_update)
        log = self.person_history(other_person).get()
        self.assertIn(
            f"Afdeling {original_department.name} (id:{original_department.pk})",
            log.change_message,
        )
        self.assertNotIn(
            f"Afdeling {other_department.name} (id:{other_department.pk})",
            log.change_message,
        )

    def test_anonymous_changes_and_unmodified_entry_are_not_logged(self):
        entry = WaitingListFactory()
        self.run_as_user(entry.person.user, lambda: entry.save())
        entry.delete()
        self.assertFalse(self.person_history(entry.person).exists())

    def test_middleware_clears_user_after_exception(self):
        person = PersonFactory()
        department = DepartmentFactory()

        def fail():
            raise ValueError("failure")

        with self.assertRaisesMessage(ValueError, "failure"):
            self.run_as_user(person.user, fail)
        WaitingList.objects.create(person=person, department=department)
        self.assertFalse(self.person_history(person).exists())

    def test_people_are_added_to_waiting_list_in_signup_order(self):
        department = DepartmentFactory()
        subscription0 = WaitingListFactory(department=department)
        with freeze_time(datetime.now() + timedelta(seconds=60)):
            subscription1 = WaitingListFactory(department=department)
        with freeze_time(datetime.now() + timedelta(seconds=120)):
            subscription2 = WaitingListFactory(department=department)

        subscriptions = WaitingList.objects.all()

        self.assertEqual(3, subscriptions.count())
        self.assertEqual(subscription0, subscriptions[0])
        self.assertEqual(subscription1, subscriptions[1])
        self.assertEqual(subscription2, subscriptions[2])

    def test_waiting_list_is_sorted_by_person_signup_date(self):
        department = DepartmentFactory()
        subscription0 = WaitingListFactory(
            person__added_at=datetime(2017, 1, 1, tzinfo=TIMEZONE),
            department=department,
        )
        subscription1 = WaitingListFactory(
            person__added_at=datetime(2015, 1, 1, tzinfo=TIMEZONE),
            department=department,
        )
        subscription2 = WaitingListFactory(
            person__added_at=datetime(2019, 1, 1, tzinfo=TIMEZONE),
            department=department,
        )

        subscriptions = WaitingList.objects.all()

        self.assertEqual(3, subscriptions.count())
        self.assertEqual(subscription1, subscriptions[0])
        self.assertEqual(subscription0, subscriptions[1])
        self.assertEqual(subscription2, subscriptions[2])

    def test_position_on_waitinglist_computed_correctly(self):
        department = DepartmentFactory()
        subscription0 = WaitingListFactory(
            department=department,
            person__added_at=datetime(2017, 1, 1, tzinfo=TIMEZONE),
        )
        self.assertEqual(1, subscription0.number_on_waiting_list())
        subscription1 = WaitingListFactory(
            department=department,
            person__added_at=datetime(2015, 1, 1, tzinfo=TIMEZONE),
        )
        self.assertEqual(2, subscription0.number_on_waiting_list())
        self.assertEqual(1, subscription1.number_on_waiting_list())

    def test_different_waitinglists_does_not_interfere(self):
        department0 = DepartmentFactory()
        department1 = DepartmentFactory()
        person = PersonFactory()
        subscription0 = WaitingListFactory(person=person, department=department0)
        subscription1 = WaitingListFactory(person=person, department=department1)

        self.assertEqual(1, subscription0.number_on_waiting_list())
        self.assertEqual(1, subscription1.number_on_waiting_list())

        fake = faker.Faker()

        # Add a lot of people with random sign-up dates to the second
        # list.
        # NB. fake.date_time() only returns past datetimes, thus all
        # subscriptions will be added infront of our new person, not
        # after
        n = 30
        for i in range(n):
            WaitingListFactory(
                person__added_at=fake.date_time(tzinfo=TIMEZONE), department=department1
            )

        # Should not interfere with position on the first list
        self.assertEqual(1, subscription0.number_on_waiting_list())

        # We are placed last on the second waiting list
        self.assertEqual(n + 1, subscription1.number_on_waiting_list())

    def test_get_by_child(self):
        departments = [DepartmentFactory(), DepartmentFactory()]
        persons = [PersonFactory(), PersonFactory()]

        # Not on wainting list yet
        self.assertEqual(len(WaitingList.get_by_child(persons[0])), 0)

        # Sign up for waiting LIst
        WaitingListFactory(person=persons[0], department=departments[0])
        WaitingListFactory(person=persons[1], department=departments[0])

        self.assertEqual(WaitingList.get_by_child(persons[0]), [(departments[0], 1)])
        self.assertEqual(WaitingList.get_by_child(persons[1]), [(departments[0], 2)])

        # Sign up for more
        WaitingListFactory(person=persons[1], department=departments[1])
        WaitingListFactory(person=persons[0], department=departments[1])

        # Checks for Ordering
        self.assertEqual(
            WaitingList.get_by_child(persons[0]),
            [(departments[0], 1), (departments[1], 1)],
        )
        self.assertEqual(
            WaitingList.get_by_child(persons[1]),
            [(departments[0], 2), (departments[1], 2)],
        )
