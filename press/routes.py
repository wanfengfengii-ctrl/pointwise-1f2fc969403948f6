from dataclasses import asdict

from edition.revisions import RevisionStore
from edition.routes import handle_get_revision, handle_register_revision
from press.backmarks import BackmarkStore, register_backmarks
from press.batches import BatchStore
from press.dispatch import issue_package
from press.sheets import build_printed_sheet
from proof.freeze import PlateStore
from proof.routes import handle_freeze_proof, handle_get_plate, handle_layout
from workbench import Problem, database, json_server, positive_integer, query_id, run_service, text


def _batch_payload(batch):
    payload = {
        'batch_id': batch.batch_id,
        'plate_id': batch.plate_id,
        'sheets': [asdict(sheet) for sheet in batch.sheets],
        'rejections': [asdict(rejection) for rejection in batch.rejections],
        'sealed': batch.package is not None,
    }
    return payload


def handle_register_sheet(db, body):
    plate_id = positive_integer(body.get('plate_id'), 'plate_id', 'invalid_sheet')
    plate = PlateStore(db).get(plate_id)
    sheet = build_printed_sheet(plate, body)
    return _batch_payload(BatchStore(db).record_sheet(sheet))


def handle_reject_sheet(db, body):
    batch_id = text(body.get('batch_id'), 'batch_id', 'invalid_rejection')
    sheet_id = text(body.get('sheet_id'), 'sheet_id', 'invalid_rejection')
    reason = text(body.get('reason'), 'reason', 'invalid_rejection')
    return _batch_payload(BatchStore(db).reject_sheet(batch_id, sheet_id, reason))


def handle_dispatch(db, body):
    batch_id = text(body.get('batch_id'), 'batch_id', 'invalid_dispatch')
    return issue_package(BatchStore(db), PlateStore(db), batch_id)


def _get_batch(db, query):
    return _batch_payload(BatchStore(db).get(query_id(query)))


def _get_package(db, query):
    package = BatchStore(db).get(query_id(query)).package
    if package is None:
        raise Problem('unissued_package', 'The batch has no fixed package', 404)
    return package


def serve_press_workbench(path, port=8701):
    with database(path, write=True) as db:
        RevisionStore(db).initialize()
        PlateStore(db).initialize()
        BatchStore(db).initialize()
        BackmarkStore(db).initialize()
    routes = {
        ('POST', '/edition/revisions'): handle_register_revision,
        ('GET', '/edition/revisions'): handle_get_revision,
        ('POST', '/proof/layout'): handle_layout,
        ('POST', '/proof/freeze'): handle_freeze_proof,
        ('GET', '/proof/plates'): handle_get_plate,
        ('POST', '/press/sheets'): handle_register_sheet,
        ('POST', '/press/backmarks'): register_backmarks,
        ('POST', '/press/rejections'): handle_reject_sheet,
        ('POST', '/press/packages'): handle_dispatch,
        ('GET', '/press/batches'): _get_batch,
        ('GET', '/press/packages'): _get_package,
    }
    return json_server(path, port, routes)


if __name__ == '__main__':
    run_service(serve_press_workbench, 'Print preparation workbench', 8701)
