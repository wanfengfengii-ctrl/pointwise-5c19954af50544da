import argparse
import json
from pathlib import Path

from parts.release import issue
from review.http import initialize, transaction
from score.drafts import save_draft
from score.notes import BusinessError
from score.revisions import freeze


def sample_score() -> dict:
    return json.loads(Path(__file__).with_name('sample-score.json').read_text(encoding='utf-8'))


def seed(database) -> dict:
    initialize(database)
    with transaction(database, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS sample_seed (id INTEGER PRIMARY KEY CHECK (id = 1), result TEXT NOT NULL)')
        row = db.execute('SELECT result FROM sample_seed WHERE id = 1').fetchone()
        if row is not None:
            return json.loads(row['result'])
        draft = save_draft(db, **sample_score(), replace=False)
        revision = freeze(db, draft.draft_id)
        release = issue(db, revision.revision_id)
        result = {'draft_id': draft.draft_id, 'revision_id': revision.revision_id, 'release_id': release.release_id}
        db.execute('INSERT INTO sample_seed(id, result) VALUES (1, ?)', (json.dumps(result),))
        return result


def main():
    parser = argparse.ArgumentParser(description='Initialize the two-seat rehearsal sample')
    parser.add_argument('--db', required=True)
    args = parser.parse_args()
    try:
        result = seed(args.db)
    except BusinessError as error:
        parser.exit(1, f'{error.code}: {error}\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
