
from matching.loader_sources import load_sources
from matching.match_find import run_matching
from matching.migrate_decisions import migrate_db
from matching.db.models import init_db


def startup():
    init_db()
    migrate_db()
#    load_sources()
#    run_matching()