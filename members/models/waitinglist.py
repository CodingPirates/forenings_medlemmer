#!/usr/bin/env python
# -*- coding: utf-8 -*-
from contextlib import contextmanager
from contextvars import ContextVar

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from members.middleware.waiting_list_log_middleware import current_waiting_list_user

_removal_reason = ContextVar("waiting_list_removal_reason", default=None)


@contextmanager
def waiting_list_removal_reason(reason):
    token = _removal_reason.set(reason)
    try:
        yield
    finally:
        _removal_reason.reset(token)


class WaitingList(models.Model):
    class Meta:
        verbose_name = "Venteliste"
        verbose_name_plural = "Ventelister"
        ordering = ["on_waiting_list_since"]

    person = models.ForeignKey("Person", on_delete=models.CASCADE)
    department = models.ForeignKey(
        "Department", on_delete=models.CASCADE, verbose_name="Afdeling"
    )
    on_waiting_list_since = models.DateTimeField(
        "Venteliste position", blank=False, null=False
    )
    added_at = models.DateTimeField(
        "Tilføjet", blank=False, null=False, default=timezone.now
    )

    def number_on_waiting_list(self):
        return (
            WaitingList.objects.filter(
                department=self.department,
                on_waiting_list_since__lt=self.on_waiting_list_since,
            ).count()
            + 1
        )

    number_on_waiting_list.short_description = "Position på venteliste"
    number_on_waiting_list.admin_order_field = "on_waiting_list_since"

    def save(self, *args, **kwargs):
        """On creation set on_waiting_list"""
        if not self.id:
            self.on_waiting_list_since = self.person.added_at
        return super(WaitingList, self).save(*args, **kwargs)

    @staticmethod
    def get_by_child(child):
        """Returns a list of (department, waitinglist_tuple) tuples"""
        waitlists = [
            (waitinglist.department, waitinglist.number_on_waiting_list())
            for waitinglist in WaitingList.objects.filter(person=child)
        ]
        waitlists.sort(key=lambda tup: tup[1])
        return waitlists

    @staticmethod
    def get_by_person(person):
        """Returns a list of (department, waitinglist_tuple) tuples"""
        waitlists = [
            (waitinglist.department, waitinglist.number_on_waiting_list())
            for waitinglist in WaitingList.objects.filter(person=person)
        ]
        waitlists.sort(key=lambda tup: tup[1])
        return waitlists


def log_waiting_list_change(instance, action, using, reason=None):
    user = current_waiting_list_user()
    if user is None:
        return

    person = instance.person
    message = (
        f"{action} venteliste: Person {person.name} (id:{person.pk}), "
        f"Afdeling {instance.department.name} (id:{instance.department_id})"
    )
    if reason:
        message += f", Årsag: {reason}"
    LogEntry.objects.using(using).create(
        user_id=user.pk,
        content_type=ContentType.objects.db_manager(using).get_for_model(person),
        object_id=person.pk,
        object_repr=str(person),
        action_flag=CHANGE,
        change_message=message,
    )


@receiver(pre_save, sender=WaitingList)
def remember_waiting_list_before_update(sender, instance, raw, using, **kwargs):
    if not raw and instance.pk and current_waiting_list_user() is not None:
        instance._previous_waiting_list = (
            sender.objects.using(using).filter(pk=instance.pk).first()
        )


@receiver(post_save, sender=WaitingList)
def log_waiting_list_addition(sender, instance, created, raw, using, **kwargs):
    if raw:
        return
    if created:
        log_waiting_list_change(instance, "Tilføjet til", using)
        return
    previous = getattr(instance, "_previous_waiting_list", None)
    if previous is None:
        return
    current = sender.objects.using(using).get(pk=instance.pk)
    if (previous.person_id, previous.department_id) != (
        current.person_id,
        current.department_id,
    ):
        log_waiting_list_change(previous, "Fjernet fra", using)
        log_waiting_list_change(current, "Tilføjet til", using)


@receiver(post_delete, sender=WaitingList)
def log_waiting_list_removal(sender, instance, using, **kwargs):
    log_waiting_list_change(instance, "Fjernet fra", using, _removal_reason.get())
