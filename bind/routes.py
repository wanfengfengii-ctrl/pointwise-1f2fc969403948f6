from dataclasses import asdict

from bind.intake import IntakeStore
from bind.jobs import JobStore
from bind.measurement import MeasurementStore, measure, remaining_readings
from bind.placement import place_half
from handoff.receipts import ReceiptStore
from handoff.routes import handle_close_job, handle_get_receipt
from workbench import database, json_server, positive_integer, query_id, run_service, text


def handle_receive_package(db, body):
    batch_id = text(body.get('batch_id'), 'batch_id', 'bad_package')
    return asdict(IntakeStore(db).receive(batch_id, body.get('package')))


def handle_placement(db, body):
    job_id = text(body.get('job_id'), 'job_id', 'invalid_placement')
    half_id = text(body.get('half_id'), 'half_id', 'invalid_placement')
    direction = text(body.get('direction'), 'direction', 'invalid_placement')
    return asdict(place_half(db, job_id, half_id, direction))


def handle_measurement(db, body):
    job_id = text(body.get('job_id'), 'job_id', 'invalid_measurement')
    half_id = text(body.get('half_id'), 'half_id', 'invalid_measurement')
    probe_id = text(body.get('probe_id'), 'probe_id', 'invalid_measurement')
    value = text(body.get('value'), 'value', 'invalid_measurement')
    job, fact = measure(db, job_id, half_id, probe_id, value)
    return _job_payload(JobStore(db), job)


def _handle_get_intake(db, query):
    return asdict(IntakeStore(db).get(query_id(query, numeric=True)))


def _job_payload(jobs, job):
    payload = {**asdict(job), 'placements': [asdict(fact) for fact in jobs.list_placements(job.job_id)]}
    received = IntakeStore(jobs.db).get(job.intake_id)
    if received.is_ambiguous:
        facts = MeasurementStore(jobs.db).list(job.job_id)
        payload['remaining_readings'] = remaining_readings(received, facts)
        payload['measurements'] = [{'half_id': fact.half_id, 'probe_id': fact.probe_id,
                                    'value': fact.value} for fact in facts]
    return payload


def _handle_open_job(db, body):
    jobs = JobStore(db)
    job_id = text(body.get('job_id'), 'job_id', 'invalid_job')
    intake_id = positive_integer(body.get('intake_id'), 'intake_id', 'invalid_job')
    return _job_payload(jobs, jobs.open_job(job_id, intake_id))


def _handle_get_job(db, query):
    jobs = JobStore(db)
    return _job_payload(jobs, jobs.get(query_id(query)))


def serve_binding_desk(path, port=8702):
    with database(path, write=True) as db:
        IntakeStore(db).initialize()
        JobStore(db).initialize()
        MeasurementStore(db).initialize()
        ReceiptStore(db).initialize()
    routes = {
        ('POST', '/binding/intakes'): handle_receive_package,
        ('GET', '/binding/intakes'): _handle_get_intake,
        ('POST', '/binding/jobs'): _handle_open_job,
        ('GET', '/binding/jobs'): _handle_get_job,
        ('POST', '/binding/placements'): handle_placement,
        ('POST', '/binding/measurements'): handle_measurement,
        ('POST', '/handoff/receipts'): handle_close_job,
        ('GET', '/handoff/receipts'): handle_get_receipt,
    }
    return json_server(path, port, routes)


if __name__ == '__main__':
    run_service(serve_binding_desk, 'Offline binding desk', 8702)
