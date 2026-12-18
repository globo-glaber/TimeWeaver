from collections import Counter
import random

from flask import current_app

from app import db
from app.models import Group, Classroom, TimeSlot, Subject, TeacherPreference, ScheduleEntry, DAYS_OF_WEEK

MAX_CLASSES_PER_DAY = 5
DEFAULT_GROUP_STUDENT_COUNT = 25
ANY_ROOM_TYPE = "Будь-яка"

PREFERRED_SLOT_BONUS = 50
NEUTRAL_SLOT_BONUS = 10
COMPACT_DAY_MIN_LOAD = 1
COMPACT_DAY_MAX_LOAD = 3
COMPACT_DAY_LOAD_BONUS = 15
EMPTY_DAY_LOAD_BONUS = 5
CAPACITY_FIT_MAX_BONUS = 15.0
CAPACITY_FIT_DECAY_SCALE = 20.0
SCORE_JITTER_MAX = 5

UNASSIGNED_REASON_NO_MATCHING_ROOM = "no_matching_room"
UNASSIGNED_REASON_DAILY_LIMIT = "daily_limit_reached"
UNASSIGNED_REASON_SLOT_CONFLICTS = "slot_conflicts"

UNASSIGNED_REASON_LABELS = {
    UNASSIGNED_REASON_NO_MATCHING_ROOM: "відсутня відповідна аудиторія потрібної місткості або типу",
    UNASSIGNED_REASON_DAILY_LIMIT: f"досягнуто денний ліміт ({MAX_CLASSES_PER_DAY} пар на день для групи)",
    UNASSIGNED_REASON_SLOT_CONFLICTS: "усі сумісні слоти зайняті конфліктами групи, викладача, аудиторії або забороненими годинами",
}


def _normalize_room_type(room_type):
    return (room_type or "").strip().casefold()


def _requires_specific_room_type(room_type_required):
    normalized = _normalize_room_type(room_type_required)
    return bool(normalized) and normalized != _normalize_room_type(ANY_ROOM_TYPE)


def _is_room_compatible(room, student_count, room_type_required):
    if room.capacity < student_count:
        return False
    if _requires_specific_room_type(room_type_required):
        return _normalize_room_type(room.room_type) == _normalize_room_type(room_type_required)
    return True


def calculate_preference_satisfaction(entries=None, teacher_prefs=None):
    if entries is None:
        entries = ScheduleEntry.query.all()

    total_classes = len(entries)
    if total_classes == 0:
        return {
            'total': 0,
            'preferred': 0,
            'unavailable': 0,
            'satisfaction_rate': 0,
        }

    if teacher_prefs is None:
        teacher_prefs = {
            (pref.teacher_id, pref.day_of_week, pref.slot_number): pref.status
            for pref in TeacherPreference.query.all()
        }

    preferred_matches = 0
    unavailable_matches = 0
    for entry in entries:
        status = teacher_prefs.get((entry.teacher_id, entry.day_of_week, entry.slot_number), 'neutral')
        if status == 'preferred':
            preferred_matches += 1
        elif status == 'unavailable':
            unavailable_matches += 1

    satisfaction_rate = round((preferred_matches / total_classes) * 100, 1)
    return {
        'total': total_classes,
        'preferred': preferred_matches,
        'unavailable': unavailable_matches,
        'satisfaction_rate': satisfaction_rate,
    }


def _format_unassigned_reasons(unassigned_reasons):
    parts = []
    for reason_key, label in UNASSIGNED_REASON_LABELS.items():
        count = unassigned_reasons.get(reason_key, 0)
        if count > 0:
            parts.append(f"{label} ({count})")
    return "; ".join(parts)


def generate_full_schedule():
    try:
        subjects = Subject.query.all()
        classrooms = Classroom.query.all()
        time_slots = TimeSlot.query.order_by(TimeSlot.slot_number).all()
        groups = {g.id: g for g in Group.query.all()}

        if not subjects:
            return False, "Немає створених предметів для генерації розкладу.", {}
        if not classrooms:
            return False, "Немає створених аудиторій для генерації розкладу.", {}
        if not time_slots:
            return False, "Немає створених часових слотів для генерації розкладу.", {}

        teacher_prefs = {
            (pref.teacher_id, pref.day_of_week, pref.slot_number): pref.status
            for pref in TeacherPreference.query.all()
        }

        sessions = []
        for subj in subjects:
            for _ in range(max(subj.hours_per_week or 0, 0)):
                sessions.append({
                    'subject_id': subj.id,
                    'group_id': subj.group_id,
                    'teacher_id': subj.teacher_id,
                    'room_type_required': subj.room_type_required,
                })

        random.shuffle(sessions)

        teacher_schedule = set()
        group_schedule = set()
        room_schedule = set()
        group_day_counts = {g_id: {day: 0 for day in DAYS_OF_WEEK} for g_id in groups}

        scheduled_entries = []
        unassigned_count = 0
        unassigned_reasons = Counter()

        for session in sessions:
            g_id = session['group_id']
            t_id = session['teacher_id']
            r_req = session['room_type_required']
            group = groups.get(g_id)
            student_count = group.student_count if group and group.student_count is not None else DEFAULT_GROUP_STUDENT_COUNT

            compatible_rooms = [
                room for room in classrooms
                if _is_room_compatible(room, student_count, r_req)
            ]
            if not compatible_rooms:
                unassigned_count += 1
                unassigned_reasons[UNASSIGNED_REASON_NO_MATCHING_ROOM] += 1
                continue

            if g_id not in group_day_counts:
                group_day_counts[g_id] = {day: 0 for day in DAYS_OF_WEEK}

            available_days = [
                day for day in DAYS_OF_WEEK
                if group_day_counts[g_id][day] < MAX_CLASSES_PER_DAY
            ]
            if not available_days:
                unassigned_count += 1
                unassigned_reasons[UNASSIGNED_REASON_DAILY_LIMIT] += 1
                continue

            candidate_options = []

            for day in available_days:
                current_day_load = group_day_counts[g_id][day]
                if COMPACT_DAY_MIN_LOAD <= current_day_load <= COMPACT_DAY_MAX_LOAD:
                    day_load_bonus = COMPACT_DAY_LOAD_BONUS
                elif current_day_load == 0:
                    day_load_bonus = EMPTY_DAY_LOAD_BONUS
                else:
                    day_load_bonus = 0

                for slot in time_slots:
                    slot_num = slot.slot_number

                    if (t_id, day, slot_num) in teacher_schedule:
                        continue
                    if (g_id, day, slot_num) in group_schedule:
                        continue

                    pref_status = teacher_prefs.get((t_id, day, slot_num), 'neutral')
                    if pref_status == 'unavailable':
                        continue

                    slot_score = day_load_bonus + random.uniform(0, SCORE_JITTER_MAX)
                    if pref_status == 'preferred':
                        slot_score += PREFERRED_SLOT_BONUS
                    elif pref_status == 'neutral':
                        slot_score += NEUTRAL_SLOT_BONUS

                    for room in compatible_rooms:
                        if (room.id, day, slot_num) in room_schedule:
                            continue

                        capacity_excess = room.capacity - student_count
                        capacity_bonus = CAPACITY_FIT_MAX_BONUS / (1.0 + capacity_excess / CAPACITY_FIT_DECAY_SCALE)
                        score = slot_score + capacity_bonus
                        candidate_options.append((score, day, slot_num, room.id))

            if candidate_options:
                candidate_options.sort(key=lambda x: x[0], reverse=True)
                _, chosen_day, chosen_slot, chosen_room_id = candidate_options[0]

                teacher_schedule.add((t_id, chosen_day, chosen_slot))
                group_schedule.add((g_id, chosen_day, chosen_slot))
                room_schedule.add((chosen_room_id, chosen_day, chosen_slot))
                group_day_counts[g_id][chosen_day] += 1

                scheduled_entries.append(ScheduleEntry(
                    group_id=g_id,
                    subject_id=session['subject_id'],
                    teacher_id=t_id,
                    classroom_id=chosen_room_id,
                    day_of_week=chosen_day,
                    slot_number=chosen_slot,
                ))
            else:
                unassigned_count += 1
                unassigned_reasons[UNASSIGNED_REASON_SLOT_CONFLICTS] += 1

        pref_stats = calculate_preference_satisfaction(scheduled_entries, teacher_prefs)

        ScheduleEntry.query.delete()
        db.session.add_all(scheduled_entries)
        db.session.commit()

        total_scheduled = len(scheduled_entries)
        stats = {
            'total_scheduled': total_scheduled,
            'unassigned': unassigned_count,
            'unassigned_reasons': dict(unassigned_reasons),
            'pref_matches': pref_stats['preferred'],
            'satisfaction_rate': pref_stats['satisfaction_rate'],
        }

        if unassigned_count > 0:
            reasons_text = _format_unassigned_reasons(unassigned_reasons)
            msg = (
                f"Розклад згенеровано. Заплановано {total_scheduled} пар, "
                f"не розміщено {unassigned_count} пар. Причини: {reasons_text}."
            )
        else:
            msg = f"Розклад успішно згенеровано. Заплановано всі {total_scheduled} пар."

        return True, msg, stats

    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Помилка при генерації розкладу")
        return False, f"Помилка при генерації розкладу: {exc}", {}

 
