import logging
from pathlib import Path
import re
import sys
from unittest.mock import patch

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app, db
from app.models import (
    Classroom,
    DAYS_OF_WEEK,
    DEFAULT_SLOTS,
    Group,
    ScheduleEntry,
    Subject,
    Teacher,
    TeacherPreference,
    TimeSlot,
)
from scheduler import (
    MAX_CLASSES_PER_DAY,
    UNASSIGNED_REASON_DAILY_LIMIT,
    UNASSIGNED_REASON_NO_MATCHING_ROOM,
    calculate_preference_satisfaction,
    generate_full_schedule,
)


class TestingConfig:
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    TESTING = True
    CSRF_ENABLED = True


def _extract_csrf_token(html):
    match = re.search(r'<meta name="csrf-token" content="([0-9a-f]+)">', html)
    assert match is not None
    return match.group(1)


@pytest.fixture
def app():
    application = create_app(TestingConfig)
    with application.app_context():
        db.create_all()
        for slot in DEFAULT_SLOTS:
            db.session.add(TimeSlot(**slot))
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def test_schedule_generation_without_conflicts(app):
    with app.app_context():
        group_small = Group(name="KN-31", student_count=20)
        group_lab = Group(name="KN-32", student_count=28)
        teacher_a = Teacher(name="Teacher A")
        teacher_b = Teacher(name="Teacher B")
        room_small = Classroom(name="101", capacity=25, room_type="Загальна")
        room_huge = Classroom(name="Hall", capacity=120, room_type="Загальна")
        room_pc = Classroom(name="Lab-1", capacity=30, room_type="Комп'ютерний клас")
        db.session.add_all([group_small, group_lab, teacher_a, teacher_b, room_small, room_huge, room_pc])
        db.session.flush()

        db.session.add_all([
            Subject(
                name="Algorithms",
                group_id=group_small.id,
                teacher_id=teacher_a.id,
                hours_per_week=3,
                subject_type="Лекція",
                room_type_required="Будь-яка",
            ),
            Subject(
                name="Web Lab",
                group_id=group_lab.id,
                teacher_id=teacher_b.id,
                hours_per_week=3,
                subject_type="Лабораторна",
                room_type_required="Комп'ютерний клас",
            ),
            TeacherPreference(
                teacher_id=teacher_a.id,
                day_of_week=DAYS_OF_WEEK[0],
                slot_number=1,
                status="unavailable",
            ),
            TeacherPreference(
                teacher_id=teacher_a.id,
                day_of_week=DAYS_OF_WEEK[1],
                slot_number=2,
                status="preferred",
            ),
        ])
        db.session.commit()

        success, _, stats = generate_full_schedule()
        assert success is True
        assert stats["total_scheduled"] == 6
        assert stats["unassigned"] == 0

        entries = ScheduleEntry.query.all()
        assert len(entries) == 6

        seen_teachers = set()
        seen_groups = set()
        seen_rooms = set()
        for entry in entries:
            teacher_key = (entry.teacher_id, entry.day_of_week, entry.slot_number)
            group_key = (entry.group_id, entry.day_of_week, entry.slot_number)
            room_key = (entry.classroom_id, entry.day_of_week, entry.slot_number)
            assert teacher_key not in seen_teachers
            assert group_key not in seen_groups
            assert room_key not in seen_rooms
            seen_teachers.add(teacher_key)
            seen_groups.add(group_key)
            seen_rooms.add(room_key)

            assert entry.classroom.capacity >= entry.group.student_count
            if entry.subject.room_type_required != "Будь-яка":
                assert entry.classroom.room_type == entry.subject.room_type_required
            assert not (
                entry.teacher_id == teacher_a.id
                and entry.day_of_week == DAYS_OF_WEEK[0]
                and entry.slot_number == 1
            )

        small_group_entries = [entry for entry in entries if entry.group_id == group_small.id]
        assert all(entry.classroom_id == room_small.id for entry in small_group_entries)


def test_hard_constraint_blocks_incompatible_classroom(app):
    with app.app_context():
        group = Group(name="IPZ-41", student_count=30)
        teacher = Teacher(name="Teacher PC")
        room = Classroom(name="Small-10", capacity=10, room_type="Загальна")
        db.session.add_all([group, teacher, room])
        db.session.flush()

        db.session.add(
            Subject(
                name="Networks",
                group_id=group.id,
                teacher_id=teacher.id,
                hours_per_week=40,
                subject_type="Лабораторна",
                room_type_required="Комп'ютерний клас",
            )
        )
        db.session.commit()

        success, message, stats = generate_full_schedule()
        assert success is True
        assert stats["total_scheduled"] == 0
        assert stats["unassigned"] == 40
        assert stats["satisfaction_rate"] == 0
        assert stats["unassigned_reasons"] == {UNASSIGNED_REASON_NO_MATCHING_ROOM: 40}
        assert ScheduleEntry.query.count() == 0
        assert "аудитор" in message.lower()


def test_daily_limit_five_classes_per_group(app):
    with app.app_context():
        group = Group(name="KB-51", student_count=25)
        teacher = Teacher(name="Teacher Full")
        room = Classroom(name="Room-30", capacity=30, room_type="Загальна")
        db.session.add_all([group, teacher, room])
        db.session.flush()

        db.session.add(
            Subject(
                name="Intensive",
                group_id=group.id,
                teacher_id=teacher.id,
                hours_per_week=30,
                subject_type="Лекція",
                room_type_required="Будь-яка",
            )
        )
        db.session.commit()

        success, message, stats = generate_full_schedule()
        assert success is True
        assert stats["total_scheduled"] == len(DAYS_OF_WEEK) * MAX_CLASSES_PER_DAY
        assert stats["unassigned"] == 5
        assert stats["unassigned_reasons"] == {UNASSIGNED_REASON_DAILY_LIMIT: 5}
        assert "денний ліміт" in message.lower()

        per_day_counts = {day: 0 for day in DAYS_OF_WEEK}
        for entry in ScheduleEntry.query.all():
            per_day_counts[entry.day_of_week] += 1
        assert all(count == MAX_CLASSES_PER_DAY for count in per_day_counts.values())


def test_schedule_replacement_is_atomic_on_error(app):
    with app.app_context():
        group = Group(name="KN-61", student_count=20)
        teacher = Teacher(name="Teacher Atomic")
        room = Classroom(name="Room-A", capacity=30, room_type="Загальна")
        db.session.add_all([group, teacher, room])
        db.session.flush()

        db.session.add(
            Subject(
                name="Databases",
                group_id=group.id,
                teacher_id=teacher.id,
                hours_per_week=4,
                subject_type="Лекція",
                room_type_required="Будь-яка",
            )
        )
        db.session.commit()

        ok, _, _ = generate_full_schedule()
        assert ok is True
        original_rows = sorted(
            (entry.id, entry.day_of_week, entry.slot_number, entry.classroom_id)
            for entry in ScheduleEntry.query.all()
        )
        assert len(original_rows) == 4

        logged_errors = []

        class ErrorCaptureHandler(logging.Handler):
            def emit(self, record):
                if record.exc_info:
                    logged_errors.append(record.getMessage())

        handler = ErrorCaptureHandler()
        app.logger.addHandler(handler)
        try:
            with patch("scheduler.random.shuffle", side_effect=RuntimeError("shuffle failure")):
                ok_shuffle, message_shuffle, _ = generate_full_schedule()
            assert ok_shuffle is False
            assert "shuffle failure" in message_shuffle
            rows_after_shuffle_error = sorted(
                (entry.id, entry.day_of_week, entry.slot_number, entry.classroom_id)
                for entry in ScheduleEntry.query.all()
            )
            assert rows_after_shuffle_error == original_rows

            with patch.object(db.session, "commit", side_effect=RuntimeError("commit failure")):
                ok_commit, message_commit, _ = generate_full_schedule()
            assert ok_commit is False
            assert "commit failure" in message_commit
            rows_after_commit_error = sorted(
                (entry.id, entry.day_of_week, entry.slot_number, entry.classroom_id)
                for entry in ScheduleEntry.query.all()
            )
            assert rows_after_commit_error == original_rows
            assert len(logged_errors) == 2
        finally:
            app.logger.removeHandler(handler)


def test_preference_satisfaction_matches_index_and_flash(app, client):
    empty_response = client.get("/")
    assert empty_response.status_code == 200
    empty_html = empty_response.get_data(as_text=True)
    assert "<h3>0%</h3>" in empty_html
    csrf_token = _extract_csrf_token(empty_html)

    with app.app_context():
        assert calculate_preference_satisfaction()["satisfaction_rate"] == 0

        group = Group(name="KN-71", student_count=20)
        teacher = Teacher(name="Teacher Metric")
        room = Classroom(name="Room-M", capacity=30, room_type="Загальна")
        db.session.add_all([group, teacher, room])
        db.session.flush()

        db.session.add_all([
            Subject(
                name="Math",
                group_id=group.id,
                teacher_id=teacher.id,
                hours_per_week=4,
                subject_type="Лекція",
                room_type_required="Будь-яка",
            ),
            TeacherPreference(
                teacher_id=teacher.id,
                day_of_week=DAYS_OF_WEEK[0],
                slot_number=1,
                status="preferred",
            ),
            TeacherPreference(
                teacher_id=teacher.id,
                day_of_week=DAYS_OF_WEEK[0],
                slot_number=2,
                status="preferred",
            ),
            TeacherPreference(
                teacher_id=teacher.id,
                day_of_week=DAYS_OF_WEEK[0],
                slot_number=3,
                status="unavailable",
            ),
        ])
        db.session.commit()

    response = client.post("/generate", data={"csrf_token": csrf_token}, follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    flash_match = re.search(r"Задоволено\s+([0-9.]+)%\s+побажань викладачів", html)
    card_match = re.search(r"<h3>([0-9.]+)%</h3>\s*<p>Побажань враховано</p>", html)
    assert flash_match is not None
    assert card_match is not None
    assert flash_match.group(1) == card_match.group(1) == "50.0"

    with app.app_context():
        assert calculate_preference_satisfaction()["satisfaction_rate"] == 50.0


def test_seed_data_is_idempotent_and_generates_schedule(app, client):
    index_response = client.get("/")
    csrf_token = _extract_csrf_token(index_response.get_data(as_text=True))

    first_seed = client.post("/seed-data", data={"csrf_token": csrf_token}, follow_redirects=True)
    assert first_seed.status_code == 200

    with app.app_context():
        first_counts = (
            Group.query.count(),
            Teacher.query.count(),
            Classroom.query.count(),
            Subject.query.count(),
            TeacherPreference.query.count(),
        )
        assert all(count > 0 for count in first_counts)
        statuses = {pref.status for pref in TeacherPreference.query.all()}
        assert statuses == {"preferred", "unavailable"}

    second_seed = client.post("/seed-data", data={"csrf_token": csrf_token}, follow_redirects=True)
    assert second_seed.status_code == 200

    with app.app_context():
        second_counts = (
            Group.query.count(),
            Teacher.query.count(),
            Classroom.query.count(),
            Subject.query.count(),
            TeacherPreference.query.count(),
        )
        assert second_counts == first_counts

    gen_response = client.post("/generate", data={"csrf_token": csrf_token}, follow_redirects=True)
    assert gen_response.status_code == 200

    with app.app_context():
        total_hours = sum(subject.hours_per_week for subject in Subject.query.all())
        assert ScheduleEntry.query.count() == total_hours


def test_destructive_routes_reject_get_with_405(client):
    assert client.get("/clear-all").status_code == 405
    assert client.get("/seed-data").status_code == 405


def test_csrf_protection_for_forms_and_api(app, client):
    index_response = client.get("/")
    csrf_token = _extract_csrf_token(index_response.get_data(as_text=True))

    assert client.post("/clear-all").status_code == 403
    assert client.post("/seed-data").status_code == 403
    assert client.post("/generate").status_code == 403

    api_blocked = client.post(
        "/api/preferences/update",
        json={
            "teacher_id": 1,
            "day": DAYS_OF_WEEK[0],
            "slot_number": 1,
            "status": "preferred",
        },
    )
    assert api_blocked.status_code == 403
    assert api_blocked.get_json()["success"] is False

    seed_response = client.post("/seed-data", data={"csrf_token": csrf_token})
    assert seed_response.status_code == 302

    with app.app_context():
        teacher_id = Teacher.query.first().id

    api_allowed = client.post(
        "/api/preferences/update",
        headers={"X-CSRFToken": csrf_token},
        json={
            "teacher_id": teacher_id,
            "day": DAYS_OF_WEEK[4],
            "slot_number": 5,
            "status": "preferred",
        },
    )
    assert api_allowed.status_code == 200
    assert api_allowed.get_json() == {"success": True, "status": "preferred"}

    with app.app_context():
        saved_pref = TeacherPreference.query.filter_by(
            teacher_id=teacher_id,
            day_of_week=DAYS_OF_WEEK[4],
            slot_number=5,
        ).first()
        assert saved_pref is not None
        assert saved_pref.status == "preferred"

    clear_response = client.post("/clear-all", data={"csrf_token": csrf_token}, follow_redirects=True)
    assert clear_response.status_code == 200

    with app.app_context():
        assert ScheduleEntry.query.count() == 0
        assert Subject.query.count() == 0
        assert TeacherPreference.query.count() == 0
        assert Teacher.query.count() == 0
        assert Group.query.count() == 0
        assert Classroom.query.count() == 0
        assert TimeSlot.query.count() == 7
