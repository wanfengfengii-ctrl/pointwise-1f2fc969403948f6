from dataclasses import dataclass
from enum import StrEnum

from workbench import Problem, object_value, text


class ReadingDirection(StrEnum):
    UPRIGHT = 'upright'
    TURNED = 'turned'


@dataclass(frozen=True)
class Page:
    page_id: str
    order: int
    direction: ReadingDirection


def parse_pages(value):
    if not isinstance(value, list) or not value:
        raise Problem('invalid_revision', 'At least one page is required')
    pages = []
    seen = set()
    for item in value:
        row = object_value(item, 'invalid_revision')
        page_id = text(row.get('page_id'), 'page_id', 'invalid_revision')
        if page_id in seen:
            raise Problem('invalid_revision', f'Duplicate page identity: {page_id}')
        order = row.get('order')
        if type(order) is not int:
            raise Problem('invalid_revision', f'Page {page_id} needs an integer order')
        try:
            direction = ReadingDirection(row.get('direction'))
        except ValueError as error:
            raise Problem('invalid_revision', f'Invalid reading direction for {page_id}') from error
        seen.add(page_id)
        pages.append(Page(page_id, order, direction))
    return tuple(pages)
