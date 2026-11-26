from dataclasses import asdict

from handoff.close import close_binding_job
from handoff.receipts import ReceiptStore
from workbench import query_id, text


def handle_close_job(db, body):
    job_id = text(body.get('job_id'), 'job_id', 'invalid_job')
    return asdict(close_binding_job(db, job_id))


def handle_get_receipt(db, query):
    receipt_id = query_id(query, numeric=True)
    return asdict(ReceiptStore(db).get(receipt_id))
