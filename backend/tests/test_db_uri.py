from app.services.db import sanitize_mongo_uri


def test_sanitize_mongo_uri_escapes_special_characters():
    raw = "mongodb+srv://arun_user:p@ss#word/1?2+3@cluster0.abc.mongodb.net/shared_calendar?retryWrites=true"
    sanitized = sanitize_mongo_uri(raw)
    assert sanitized == (
        "mongodb+srv://arun_user:p%40ss%23word%2F1%3F2%2B3@cluster0.abc.mongodb.net/"
        "shared_calendar?retryWrites=true"
    )


def test_sanitize_mongo_uri_is_idempotent_for_already_escaped():
    already = "mongodb+srv://arun_user:p%40ss%23123@cluster0.abc.mongodb.net/shared_calendar"
    assert sanitize_mongo_uri(already) == already
