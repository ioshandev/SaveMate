from database.db import _postgres_sql


def test_postgres_sql_converts_positional_placeholders():
    assert _postgres_sql("SELECT * FROM users WHERE id = ? AND language = ?") == (
        "SELECT * FROM users WHERE id = $1 AND language = $2"
    )


def test_postgres_sql_converts_sqlite_relative_datetime():
    query = _postgres_sql("SELECT * FROM users WHERE registered_at >= datetime('now', ?)")
    assert query == "SELECT * FROM users WHERE registered_at >= NOW() + ($1::text)::interval"


def test_postgres_sql_converts_literal_relative_datetime():
    query = _postgres_sql("SELECT COUNT(*) FROM users WHERE registered_at >= datetime('now', '-7 days')")
    assert query == "SELECT COUNT(*) FROM users WHERE registered_at >= (NOW() + INTERVAL '-7 days')"


def test_postgres_sql_does_not_replace_question_marks_inside_strings():
    assert _postgres_sql("SELECT '?' AS marker, id FROM users WHERE id = ?") == (
        "SELECT '?' AS marker, id FROM users WHERE id = $1"
    )
