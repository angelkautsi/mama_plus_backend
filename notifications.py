from sqlalchemy.orm import Session

from database.models import Notification, User


def record_notification(
    db: Session,
    user_id: int,
    title: str,
    message: str,
    notification_type: str,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    deduplicate: bool = True,
) -> None:
    if deduplicate:
        query = db.query(Notification.notification_id).filter(
            Notification.user_id == user_id,
            Notification.notification_type == notification_type,
            Notification.message == message,
        )
        query = query.filter(
            Notification.target_type.is_(None)
            if target_type is None
            else Notification.target_type == target_type
        )
        query = query.filter(
            Notification.target_id.is_(None)
            if target_id is None
            else Notification.target_id == target_id
        )
        if query.first() is not None:
            return

    db.add(
        Notification(
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notification_type,
            target_type=target_type,
            target_id=target_id,
        )
    )


def notify_administrators(
    db: Session,
    title: str,
    message: str,
    notification_type: str,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    exclude_user_id: int | None = None,
    deduplicate: bool = True,
) -> None:
    admin_ids = db.query(User.user_id).filter(
        User.role == "admin",
        User.is_active.is_(True),
    )
    if exclude_user_id is not None:
        admin_ids = admin_ids.filter(User.user_id != exclude_user_id)

    for (admin_id,) in admin_ids.all():
        record_notification(
            db,
            admin_id,
            title,
            message,
            notification_type,
            target_type=target_type,
            target_id=target_id,
            deduplicate=deduplicate,
        )
