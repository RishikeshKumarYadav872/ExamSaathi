from app.worker.celery_app import celery_app, ping


def test_ping_task_is_registered_and_runs() -> None:
    assert "system.ping" in celery_app.tasks
    assert ping() == "pong"


def test_settings_that_protect_jobs_and_logs() -> None:
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.worker_redirect_stdouts is False
    assert celery_app.conf.task_soft_time_limit < celery_app.conf.task_time_limit
