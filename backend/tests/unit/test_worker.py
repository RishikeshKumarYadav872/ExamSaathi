from app.ingestion.pdf_reader import EXTRACT_TIMEOUT_SECONDS
from app.services.processing import WORK_PATIENCE
from app.worker import queue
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


def test_queue_names_and_timer_match_real_tasks() -> None:
    celery_app.loader.import_default_modules()  # What a worker does when it starts.
    names = {value for name, value in vars(queue).items() if name.isupper()}
    assert len(names) == 5
    assert names <= set(celery_app.tasks)
    scheduled = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
    assert scheduled == {queue.REQUEUE_OVERDUE, queue.CLEAN_UP}


def test_only_study_material_goes_to_the_worker_with_the_key() -> None:
    def queue_of(task: str) -> str:
        return str(celery_app.amqp.router.route({}, task)["queue"].name)

    assert queue_of(queue.MAKE_STUDY_MATERIAL) == queue_of(queue.EVALUATE) == "study"
    assert queue_of(queue.PROCESS_DOCUMENT) == queue_of(queue.REQUEUE_OVERDUE) == "celery"
    assert queue_of(queue.CLEAN_UP) == "celery"  # Only that worker has the files.


def test_a_running_job_is_never_seen_as_dead() -> None:
    # Reading a PDF is the longest step without a report. Then there must be time to split it.
    assert WORK_PATIENCE.total_seconds() >= 2 * EXTRACT_TIMEOUT_SECONDS


def test_redis_does_not_give_a_running_job_to_another_worker() -> None:
    default_visibility_timeout = 3600
    assert "visibility_timeout" not in celery_app.conf.broker_transport_options
    assert celery_app.conf.task_time_limit < default_visibility_timeout
