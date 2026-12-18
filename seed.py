from app import db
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


def seed_data():
    """Replaces existing database content with a realistic demonstration dataset."""
    db.create_all()

    ScheduleEntry.query.delete()
    Subject.query.delete()
    TeacherPreference.query.delete()
    Teacher.query.delete()
    Group.query.delete()
    Classroom.query.delete()
    TimeSlot.query.delete()
    db.session.flush()

    for slot_data in DEFAULT_SLOTS:
        db.session.add(TimeSlot(**slot_data))

    groups = [
        Group(name="ІПЗ-21-1", student_count=28),
        Group(name="КН-22-1", student_count=22),
        Group(name="КБ-23-1", student_count=18),
    ]
    db.session.add_all(groups)

    teachers = [
        Teacher(name="Коваленко О.М.", title="Професор", color="#1e40af"),
        Teacher(name="Шевченко І.В.", title="Доцент", color="#047857"),
        Teacher(name="Мельник С.П.", title="Старший викладач", color="#c2410c"),
        Teacher(name="Бондаренко Т.О.", title="Асистент", color="#7c3aed"),
    ]
    db.session.add_all(teachers)

    classrooms = [
        Classroom(name="101", capacity=60, room_type="Загальна"),
        Classroom(name="204", capacity=30, room_type="Загальна"),
        Classroom(name="208", capacity=22, room_type="Загальна"),
        Classroom(name="305-ПК", capacity=30, room_type="Комп'ютерний клас"),
        Classroom(name="307-ПК", capacity=25, room_type="Комп'ютерний клас"),
        Classroom(name="402-Лаб", capacity=30, room_type="Лабораторія"),
    ]
    db.session.add_all(classrooms)
    db.session.flush()

    group_ipz, group_kn, group_kb = groups
    teacher_kovalenko, teacher_shevchenko, teacher_melnyk, teacher_bondarenko = teachers

    subjects = [
        Subject(
            name="Алгоритми та структури даних",
            group_id=group_ipz.id,
            teacher_id=teacher_kovalenko.id,
            hours_per_week=2,
            subject_type="Лекція",
            room_type_required="Будь-яка",
        ),
        Subject(
            name="Веб-програмування",
            group_id=group_ipz.id,
            teacher_id=teacher_melnyk.id,
            hours_per_week=2,
            subject_type="Лабораторна",
            room_type_required="Комп'ютерний клас",
        ),
        Subject(
            name="Бази даних",
            group_id=group_ipz.id,
            teacher_id=teacher_shevchenko.id,
            hours_per_week=2,
            subject_type="Практика",
            room_type_required="Будь-яка",
        ),
        Subject(
            name="Операційні системи",
            group_id=group_ipz.id,
            teacher_id=teacher_bondarenko.id,
            hours_per_week=1,
            subject_type="Лабораторна",
            room_type_required="Лабораторія",
        ),
        Subject(
            name="Дискретна математика",
            group_id=group_kn.id,
            teacher_id=teacher_kovalenko.id,
            hours_per_week=2,
            subject_type="Лекція",
            room_type_required="Будь-яка",
        ),
        Subject(
            name="Об'єктно-орієнтоване програмування",
            group_id=group_kn.id,
            teacher_id=teacher_melnyk.id,
            hours_per_week=2,
            subject_type="Лабораторна",
            room_type_required="Комп'ютерний клас",
        ),
        Subject(
            name="Комп'ютерні мережі",
            group_id=group_kn.id,
            teacher_id=teacher_shevchenko.id,
            hours_per_week=2,
            subject_type="Лабораторна",
            room_type_required="Лабораторія",
        ),
        Subject(
            name="Основи кібербезпеки",
            group_id=group_kb.id,
            teacher_id=teacher_shevchenko.id,
            hours_per_week=2,
            subject_type="Лекція",
            room_type_required="Будь-яка",
        ),
        Subject(
            name="Криптографічний захист",
            group_id=group_kb.id,
            teacher_id=teacher_bondarenko.id,
            hours_per_week=2,
            subject_type="Практика",
            room_type_required="Будь-яка",
        ),
        Subject(
            name="Захист веб-додатків",
            group_id=group_kb.id,
            teacher_id=teacher_melnyk.id,
            hours_per_week=2,
            subject_type="Лабораторна",
            room_type_required="Комп'ютерний клас",
        ),
    ]
    db.session.add_all(subjects)

    mon, tue, wed, thu, fri = DAYS_OF_WEEK
    preferences = [
        TeacherPreference(teacher_id=teacher_kovalenko.id, day_of_week=mon, slot_number=1, status="preferred"),
        TeacherPreference(teacher_id=teacher_kovalenko.id, day_of_week=mon, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_kovalenko.id, day_of_week=tue, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_kovalenko.id, day_of_week=fri, slot_number=6, status="unavailable"),
        TeacherPreference(teacher_id=teacher_kovalenko.id, day_of_week=fri, slot_number=7, status="unavailable"),
        TeacherPreference(teacher_id=teacher_shevchenko.id, day_of_week=tue, slot_number=1, status="preferred"),
        TeacherPreference(teacher_id=teacher_shevchenko.id, day_of_week=tue, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_shevchenko.id, day_of_week=wed, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_shevchenko.id, day_of_week=mon, slot_number=1, status="unavailable"),
        TeacherPreference(teacher_id=teacher_melnyk.id, day_of_week=wed, slot_number=1, status="preferred"),
        TeacherPreference(teacher_id=teacher_melnyk.id, day_of_week=wed, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_melnyk.id, day_of_week=thu, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_melnyk.id, day_of_week=fri, slot_number=1, status="unavailable"),
        TeacherPreference(teacher_id=teacher_bondarenko.id, day_of_week=thu, slot_number=1, status="preferred"),
        TeacherPreference(teacher_id=teacher_bondarenko.id, day_of_week=fri, slot_number=2, status="preferred"),
        TeacherPreference(teacher_id=teacher_bondarenko.id, day_of_week=mon, slot_number=7, status="unavailable"),
    ]
    db.session.add_all(preferences)
    db.session.commit()


if __name__ == '__main__':
    from app import create_app

    app = create_app()
    with app.app_context():
        seed_data()

