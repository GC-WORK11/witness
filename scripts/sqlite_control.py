"""Genuine indexed-SQL control for the maintenance experiment: normalized SQLite tables,
indexed joins, NOT EXISTS anti-joins, SQL-side mutations, independent state reconstruction."""
import sqlite3


class SQLiteControl:
    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(path)
        self.db.execute('CREATE TABLE doc_keys (doc_idx INTEGER NOT NULL, key TEXT NOT NULL, PRIMARY KEY (doc_idx, key))')
        self.db.execute('CREATE INDEX idx_dk_key ON doc_keys (key, doc_idx)')
        self.db.execute('CREATE TABLE evidence (doc_idx INTEGER NOT NULL, key TEXT NOT NULL, '
                        'evidence_id TEXT, quote TEXT, start_off INTEGER, end_off INTEGER, '
                        'source_id TEXT, source_version TEXT, PRIMARY KEY (doc_idx, key))')
        self.db.execute('CREATE INDEX idx_ev_key ON evidence (key, doc_idx)')

    def add_key(self, doc_idx, key, ev=None):
        self.db.execute('INSERT OR REPLACE INTO doc_keys (doc_idx, key) VALUES (?,?)', (doc_idx, key))
        if ev:
            quote, st, en, sid, sv, evid = ev
            self.db.execute('INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?,?,?,?)',
                            (doc_idx, key, evid, quote, st, en, sid, sv))
        else:
            self.db.execute('DELETE FROM evidence WHERE doc_idx=? AND key=?', (doc_idx, key))

    def remove_key(self, doc_idx, key):
        self.db.execute('DELETE FROM doc_keys WHERE doc_idx=? AND key=?', (doc_idx, key))
        self.db.execute('DELETE FROM evidence WHERE doc_idx=? AND key=?', (doc_idx, key))

    def replace_evidence(self, doc_idx, key, ev):
        quote, st, en, sid, sv, evid = ev
        self.db.execute('INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?,?,?,?)',
                        (doc_idx, key, evid, quote, st, en, sid, sv))

    def eval_query(self, q):
        """Strict conjunctive evaluation as an actual SQL query: chained joins for positive
        keys, NOT EXISTS anti-joins for negatives. Returns (docs, proofs, query_plan)."""
        pos = sorted(q['pos'])
        neg = sorted(q['neg'])
        if not pos:
            return [], {}, []
        joins = ['FROM doc_keys d0']
        wheres = ['d0.key = ?']
        params = [pos[0]]
        for i, k in enumerate(pos[1:], 1):
            joins.append(f'JOIN doc_keys d{i} ON d{i}.doc_idx = d0.doc_idx AND d{i}.key = ?')
            params.append(k)
        for j, nk in enumerate(neg):
            wheres.append(f'NOT EXISTS (SELECT 1 FROM doc_keys dn{j} WHERE dn{j}.doc_idx = d0.doc_idx AND dn{j}.key = ?)')
            params.append(nk)
        sql = 'SELECT DISTINCT d0.doc_idx ' + ' '.join(joins) + ' WHERE ' + ' AND '.join(wheres) + ' ORDER BY d0.doc_idx'
        plan = [r[-1] for r in self.db.execute('EXPLAIN QUERY PLAN ' + sql, params).fetchall()]
        rows = [r[0] for r in self.db.execute(sql, params).fetchall()]
        proofs = {}
        marks = ','.join('?' * len(pos))
        for di in rows:
            tuples = []
            evrows = self.db.execute(
                f'SELECT key, evidence_id, quote, start_off, end_off, source_id, source_version '
                f'FROM evidence WHERE doc_idx=? AND key IN ({marks})', [di] + pos).fetchall()
            evmap = {r[0]: r for r in evrows}
            for k in pos:
                r = evmap.get(k)
                if r:
                    tuples.append({'key': k, 'evidence_id': r[1], 'quote': r[2], 'start': r[3], 'end': r[4],
                                   'source_id': r[5], 'source_version': r[6]})
                else:
                    tuples.append({'key': k, 'evidence_id': None})
            proofs[str(di)] = tuples
        return rows, proofs, plan

    def eval_all(self, queries):
        answers = {}
        plans = {}
        for q in queries:
            rows, proofs, plan = self.eval_query(q)
            answers[q['id']] = rows
            answers[q['id'] + '::proofs'] = proofs
            plans[q['id']] = plan
        return answers, plans
