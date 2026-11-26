from dataclasses import asdict

from edition.pages import parse_pages
from edition.revisions import RevisionStore
from workbench import query_id, text


def _revision_payload(revision):
    return {
        'revision_id': revision.revision_id,
        'title': revision.title,
        'pages': [asdict(page) for page in revision.sequence.pages],
    }


def handle_register_revision(db, body):
    title = text(body.get('title'), 'title', 'invalid_revision')
    pages = parse_pages(body.get('pages'))
    return _revision_payload(RevisionStore(db).register(title, pages))


def handle_get_revision(db, query):
    revision_id = query_id(query, numeric=True)
    return _revision_payload(RevisionStore(db).get(revision_id))
