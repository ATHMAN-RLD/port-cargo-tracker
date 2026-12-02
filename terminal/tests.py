from datetime import timedelta
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import (
    Berth,
    Container,
    GateEvent,
    Tariff,
    Vessel,
    VesselCall,
    YardSlot,
)


def make_world():
    """One vessel, one berth, one booked call, one slot, one tariff."""
    vessel = Vessel.objects.create(
        imo_number="1234777", name="MV Kenya Star", length_m=250, draft_m=12
    )
    berth = Berth.objects.create(name="Berth 1", length_m=300, max_draft_m=14)
    call = VesselCall.objects.create(
        vessel=vessel,
        berth=berth,
        eta="2026-11-01T08:00:00Z",
        etd="2026-11-02T08:00:00Z",
    )
    slot = YardSlot.objects.create(block="A", bay=1, row=1, tier=1)
    Tariff.objects.create(size_ft=40, free_days=3, daily_rate_kes="2000.00")
    return vessel, berth, call, slot


class StorageChargeTests(TestCase):
    """The billing rule, tested without the API."""

    def setUp(self):
        _, _, self.call, self.slot = make_world()

    def make_container(self, arrived_at, **extra):
        return Container.objects.create(
            number="MSKU1234567",
            size_ft=40,
            status=Container.Status.IN_YARD,
            vessel_call=self.call,
            slot=self.slot,
            arrived_at=arrived_at,
            **extra,
        )

    def test_part_of_a_day_counts_as_a_full_day(self):
        # 6 days 1 hour -> 7 days stored, 3 free, 4 chargeable, 4 x 2000
        box = self.make_container(timezone.now() - timedelta(days=6, hours=1))
        charge = box.storage_charge()
        self.assertEqual(charge["days_stored"], 7)
        self.assertEqual(charge["chargeable_days"], 4)
        self.assertEqual(float(charge["amount_kes"]), 8000.0)
        self.assertTrue(charge["still_in_yard"])

    def test_inside_free_days_costs_nothing(self):
        box = self.make_container(timezone.now() - timedelta(days=2))
        self.assertEqual(float(box.storage_charge()["amount_kes"]), 0.0)

    def test_no_arrival_time_gives_none(self):
        box = self.make_container(None)
        self.assertIsNone(box.storage_charge())

    def test_no_matching_tariff_gives_none(self):
        Tariff.objects.all().delete()
        box = self.make_container(timezone.now() - timedelta(days=5))
        self.assertIsNone(box.storage_charge())

    def test_fee_freezes_at_gate_out(self):
        # Arrived 9.5 days ago, left 2 days ago -> stored 7.5 days -> 8 days.
        # If the clock wrongly ran to "now", this would be 10 days.
        now = timezone.now()
        box = self.make_container(now - timedelta(days=9, hours=12))
        event = GateEvent.objects.create(
            container=box, direction="OUT", truck_plate="KDG 123A"
        )
        # timestamp is auto_now_add, so backdate it with update()
        GateEvent.objects.filter(pk=event.pk).update(timestamp=now - timedelta(days=2))
        charge = box.storage_charge()
        self.assertFalse(charge["still_in_yard"])
        self.assertEqual(charge["days_stored"], 8)
        self.assertEqual(charge["chargeable_days"], 5)
        self.assertEqual(float(charge["amount_kes"]), 10000.0)


class ActualTimeRulesTests(TestCase):
    """ATA/ATD record what really happened, so they have rules too."""

    def setUp(self):
        self.vessel, self.berth, self.call, _ = make_world()

    def check(self, **changes):
        for name, value in changes.items():
            setattr(self.call, name, value)
        self.call.clean()

    def test_valid_actual_times_pass(self):
        now = timezone.now()
        self.check(ata=now - timedelta(days=2), atd=now - timedelta(days=1))

    def test_actual_arrival_in_future_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, "cannot be in the future"):
            self.check(ata=timezone.now() + timedelta(days=1))

    def test_actual_departure_in_future_is_rejected(self):
        now = timezone.now()
        with self.assertRaisesMessage(ValidationError, "cannot be in the future"):
            self.check(ata=now - timedelta(days=1), atd=now + timedelta(days=1))

    def test_departure_before_arrival_is_rejected(self):
        now = timezone.now()
        with self.assertRaisesMessage(ValidationError, "must be after actual arrival"):
            self.check(ata=now - timedelta(days=1), atd=now - timedelta(days=2))

    def test_departure_without_arrival_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, "needs an actual arrival"):
            self.check(atd=timezone.now() - timedelta(days=1))

    def test_blank_eta_does_not_crash(self):
        # A blank field used to cause a TypeError instead of a clean message
        self.check(eta=None)


ON_POSTGRES = connection.vendor == "postgresql"


class DatabaseGuardTests(TestCase):
    """Rules the database enforces itself, even when clean() is skipped.

    objects.create() does not call clean(), so these tests show what
    happens if the Python checks are bypassed or two requests race.
    """

    def setUp(self):
        # make_world books Berth 1 from 1 Nov 08:00 to 2 Nov 08:00
        self.vessel, self.berth, self.call, _ = make_world()

    def book(self, eta, etd, berth="same"):
        return VesselCall.objects.create(
            vessel=self.vessel,
            berth=self.berth if berth == "same" else berth,
            eta=eta,
            etd=etd,
        )

    def test_departure_before_arrival_is_blocked(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.book("2026-12-05T08:00:00Z", "2026-12-01T08:00:00Z", berth=None)

    @skipUnless(ON_POSTGRES, "berth-overlap guard is PostgreSQL-only")
    def test_overlap_on_same_berth_is_blocked(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.book("2026-11-01T20:00:00Z", "2026-11-03T08:00:00Z")

    @skipUnless(ON_POSTGRES, "berth-overlap guard is PostgreSQL-only")
    def test_back_to_back_on_same_berth_is_allowed(self):
        # arrives at the exact minute the first ship leaves
        self.book("2026-11-02T08:00:00Z", "2026-11-03T08:00:00Z")
        self.assertEqual(VesselCall.objects.count(), 2)

    @skipUnless(ON_POSTGRES, "berth-overlap guard is PostgreSQL-only")
    def test_same_times_on_another_berth_are_allowed(self):
        other = Berth.objects.create(name="Berth 2", length_m=300, max_draft_m=14)
        self.book("2026-11-01T08:00:00Z", "2026-11-02T08:00:00Z", berth=other)
        self.assertEqual(VesselCall.objects.count(), 2)

    @skipUnless(ON_POSTGRES, "berth-overlap guard is PostgreSQL-only")
    def test_calls_without_a_berth_may_overlap(self):
        self.book("2026-11-01T08:00:00Z", "2026-11-02T08:00:00Z", berth=None)
        self.book("2026-11-01T09:00:00Z", "2026-11-02T09:00:00Z", berth=None)
        self.assertEqual(VesselCall.objects.count(), 3)


class GateRulesTests(TestCase):
    def setUp(self):
        _, _, self.call, self.slot = make_world()
        self.box = Container.objects.create(
            number="MSKU1234567",
            size_ft=40,
            status=Container.Status.IN_YARD,
            vessel_call=self.call,
            slot=self.slot,
        )

    def test_gate_out_updates_status_and_frees_slot(self):
        GateEvent.objects.create(
            container=self.box, direction="OUT", truck_plate="KDG 123A"
        )
        self.box.refresh_from_db()
        self.assertEqual(self.box.status, Container.Status.GATED_OUT)
        self.assertIsNone(self.box.slot)

    def test_gate_in_leaves_container_unchanged(self):
        GateEvent.objects.create(
            container=self.box, direction="IN", truck_plate="KAA 111A"
        )
        self.box.refresh_from_db()
        self.assertEqual(self.box.status, Container.Status.IN_YARD)
        self.assertEqual(self.box.slot, self.slot)


class ApiTests(APITestCase):
    def setUp(self):
        # The API requires a login, so every test here acts as a signed-in user
        user = get_user_model().objects.create_user("clerk", password="Pw-12345!")
        self.client.force_authenticate(user=user)
        self.vessel, self.berth, self.call, self.slot = make_world()
        self.box = Container.objects.create(
            number="MSKU1234567",
            size_ft=40,
            status=Container.Status.IN_YARD,
            vessel_call=self.call,
            slot=self.slot,
            arrived_at=timezone.now() - timedelta(days=4, hours=12),
        )

    def other_vessel(self, imo):
        return Vessel.objects.create(
            imo_number=imo, name=f"MV {imo}", length_m=200, draft_m=10
        )

    def test_every_list_endpoint_responds(self):
        for name in (
            "vessels", "berths", "vessel-calls", "yard-slots",
            "tariffs", "containers", "gate-events",
        ):
            with self.subTest(endpoint=name):
                self.assertEqual(self.client.get(f"/api/{name}/").status_code, 200)

    def test_container_list_includes_storage_charge(self):
        data = self.client.get("/api/containers/").json()
        charge = data[0]["storage_charge"]
        self.assertEqual(charge["days_stored"], 5)
        self.assertEqual(charge["chargeable_days"], 2)
        self.assertEqual(float(charge["amount_kes"]), 4000.0)

    def test_overlapping_call_is_rejected(self):
        r = self.client.post(
            "/api/vessel-calls/",
            {
                "vessel": self.other_vessel("1234000").id,
                "berth": self.berth.id,
                "eta": "2026-11-01T20:00:00Z",
                "etd": "2026-11-03T08:00:00Z",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn("already booked", str(r.json()))

    def test_back_to_back_call_is_accepted(self):
        r = self.client.post(
            "/api/vessel-calls/",
            {
                "vessel": self.other_vessel("1234001").id,
                "berth": self.berth.id,
                "eta": "2026-11-02T09:00:00Z",
                "etd": "2026-11-03T08:00:00Z",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 201, r.content)

    def test_departure_before_arrival_is_rejected(self):
        r = self.client.post(
            "/api/vessel-calls/",
            {
                "vessel": self.other_vessel("1234002").id,
                "berth": self.berth.id,
                "eta": "2026-11-10T09:00:00Z",
                "etd": "2026-11-05T08:00:00Z",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("Departure must be after arrival", str(r.json()))

    def test_gate_out_through_api_then_repeat_is_refused(self):
        payload = {
            "container": self.box.id,
            "direction": "OUT",
            "truck_plate": "KDG 123A",
            "appointment_ref": "APT-001",
        }
        first = self.client.post("/api/gate-events/", payload, format="json")
        self.assertEqual(first.status_code, 201, first.content)
        self.box.refresh_from_db()
        self.assertEqual(self.box.status, Container.Status.GATED_OUT)
        self.assertIsNone(self.box.slot)

        again = self.client.post("/api/gate-events/", payload, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertIn("in the yard", str(again.json()))
        self.assertEqual(GateEvent.objects.count(), 1)

    @skipUnless(ON_POSTGRES, "berth-overlap guard is PostgreSQL-only")
    def test_race_on_a_berth_gives_a_clean_400_not_a_crash(self):
        # Pretend two requests both passed clean() at the same instant
        with mock.patch.object(VesselCall, "clean", lambda self: None):
            r = self.client.post(
                "/api/vessel-calls/",
                {
                    "vessel": self.other_vessel("1234003").id,
                    "berth": self.berth.id,
                    "eta": "2026-11-01T20:00:00Z",
                    "etd": "2026-11-03T08:00:00Z",
                },
                format="json",
            )
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn("already booked", str(r.json()))
        self.assertEqual(VesselCall.objects.count(), 1)

    def test_bad_dates_that_slip_past_clean_give_a_clean_400(self):
        with mock.patch.object(VesselCall, "clean", lambda self: None):
            r = self.client.post(
                "/api/vessel-calls/",
                {
                    "vessel": self.other_vessel("1234004").id,
                    "eta": "2026-12-05T08:00:00Z",
                    "etd": "2026-12-01T08:00:00Z",
                },
                format="json",
            )
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn("Departure must be after arrival", str(r.json()))

    def test_api_rejects_future_actual_arrival(self):
        r = self.client.patch(
            f"/api/vessel-calls/{self.call.id}/",
            {"ata": (timezone.now() + timedelta(days=3)).isoformat()},
            format="json",
        )
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn("future", str(r.json()))

    def test_protected_data_cannot_be_edited_through_api(self):
        url = f"/api/containers/{self.box.id}/"
        self.assertEqual(
            self.client.patch(url, {"status": "ON_VESSEL"}, format="json").status_code,
            405,
        )
        self.assertEqual(
            self.client.delete(f"/api/vessels/{self.vessel.id}/").status_code, 405
        )
        event = GateEvent.objects.create(
            container=self.box, direction="IN", truck_plate="KAA 111A"
        )
        self.assertEqual(
            self.client.delete(f"/api/gate-events/{event.id}/").status_code, 405
        )


class CallStatusTests(APITestCase):
    """The status follows from the actual times; nobody types it in."""

    def setUp(self):
        user = get_user_model().objects.create_user("clerk", password="Pw-12345!")
        self.client.force_authenticate(user=user)
        self.vessel, self.berth, self.call, _ = make_world()
        self.url = f"/api/vessel-calls/{self.call.id}"

    def status(self):
        self.call.refresh_from_db()
        return self.call.status

    def test_new_call_is_expected(self):
        self.assertEqual(self.status(), "EXPECTED")

    def test_arrive_sets_time_and_status(self):
        r = self.client.post(f"{self.url}/arrive/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["status"], "ALONGSIDE")
        self.assertIsNotNone(r.json()["ata"])
        self.assertEqual(self.status(), "ALONGSIDE")

    def test_depart_after_arrive_sets_departed(self):
        self.client.post(f"{self.url}/arrive/")
        r = self.client.post(f"{self.url}/depart/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.status(), "DEPARTED")
        self.assertIsNotNone(self.call.atd)

    def test_cannot_depart_before_arriving(self):
        r = self.client.post(f"{self.url}/depart/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("not arrived", str(r.json()))
        self.assertEqual(self.status(), "EXPECTED")

    def test_cannot_arrive_twice(self):
        self.client.post(f"{self.url}/arrive/")
        first = VesselCall.objects.get(pk=self.call.pk).ata
        r = self.client.post(f"{self.url}/arrive/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already arrived", str(r.json()))
        self.assertEqual(VesselCall.objects.get(pk=self.call.pk).ata, first)

    def test_cannot_depart_twice(self):
        self.client.post(f"{self.url}/arrive/")
        self.client.post(f"{self.url}/depart/")
        r = self.client.post(f"{self.url}/depart/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("already departed", str(r.json()))

    def test_unknown_call_gives_404(self):
        self.assertEqual(self.client.post("/api/vessel-calls/9999/arrive/").status_code, 404)

    def test_status_cannot_be_set_by_hand_through_the_api(self):
        r = self.client.patch(self.url + "/", {"status": "DEPARTED"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.status(), "EXPECTED")

    def test_entering_actual_times_by_hand_also_updates_status(self):
        now = timezone.now()
        self.call.ata = now - timedelta(days=2)
        self.call.save()
        self.assertEqual(self.status(), "ALONGSIDE")
        self.call.atd = now - timedelta(days=1)
        self.call.save()
        self.assertEqual(self.status(), "DEPARTED")
        self.call.ata = None
        self.call.atd = None
        self.call.save()
        self.assertEqual(self.status(), "EXPECTED")

    def test_anonymous_cannot_record_arrival(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(f"{self.url}/arrive/").status_code, 401)
        self.assertEqual(self.status(), "EXPECTED")


class BerthLocationTests(APITestCase):
    """Berths can have a place on the map, but do not need one."""

    def setUp(self):
        user = get_user_model().objects.create_user("clerk", password="Pw-12345!")
        self.client.force_authenticate(user=user)
        self.vessel, self.berth, self.call, _ = make_world()

    def test_location_is_optional(self):
        self.berth.full_clean()  # no latitude, no longitude: fine
        self.assertIsNone(self.berth.latitude)

    def test_valid_location_passes(self):
        self.berth.latitude = -4.0627
        self.berth.longitude = 39.6663
        self.berth.full_clean()

    def test_latitude_out_of_range_is_rejected(self):
        self.berth.latitude = 95
        self.berth.longitude = 39.6
        with self.assertRaises(ValidationError):
            self.berth.full_clean()

    def test_longitude_out_of_range_is_rejected(self):
        self.berth.latitude = -4.0
        self.berth.longitude = 181
        with self.assertRaises(ValidationError):
            self.berth.full_clean()

    def test_one_coordinate_alone_is_rejected(self):
        self.berth.latitude = -4.0627
        with self.assertRaises(ValidationError):
            self.berth.full_clean()

    def test_api_returns_the_location(self):
        self.berth.latitude = -4.0627
        self.berth.longitude = 39.6663
        self.berth.save()
        data = self.client.get("/api/berths/").json()
        self.assertEqual(data[0]["latitude"], -4.0627)
        self.assertEqual(data[0]["longitude"], 39.6663)

    def test_api_returns_null_for_a_berth_without_location(self):
        data = self.client.get("/api/berths/").json()
        self.assertIsNone(data[0]["latitude"])
        self.assertIsNone(data[0]["longitude"])


class AuthTests(APITestCase):
    """Nobody gets data or makes changes without logging in first."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "clerk", password="Pw-12345!"
        )
        make_world()

    def test_anonymous_cannot_read(self):
        self.assertEqual(self.client.get("/api/containers/").status_code, 401)

    def test_anonymous_cannot_write(self):
        r = self.client.post(
            "/api/gate-events/",
            {"container": 1, "direction": "IN", "truck_plate": "KAA 111A"},
            format="json",
        )
        self.assertEqual(r.status_code, 401)
        self.assertEqual(GateEvent.objects.count(), 0)

    def test_login_returns_a_token_that_unlocks_the_api(self):
        r = self.client.post(
            "/api/auth/token/",
            {"username": "clerk", "password": "Pw-12345!"},
            format="json",
        )
        self.assertEqual(r.status_code, 200, r.content)
        token = r.json()["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/containers/").status_code, 200)

    def test_wrong_password_gets_no_token(self):
        r = self.client.post(
            "/api/auth/token/",
            {"username": "clerk", "password": "wrong"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("token", r.json())

    def test_a_made_up_token_is_refused(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")
        self.assertEqual(self.client.get("/api/containers/").status_code, 401)  