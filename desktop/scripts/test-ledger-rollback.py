import sqlite3, tempfile, unittest
from pathlib import Path
import deployment as d

class Rollback(unittest.TestCase):
    def test_new_orders_survive_and_incompatible_database_blocks_rollback(self):
        with tempfile.TemporaryDirectory(dir=d.ROOT/'.build') as td:
            base=Path(td).resolve()/'user'
            path=base/'trading/execution/trade.db'
            path.parent.mkdir(parents=True)
            db=sqlite3.connect(path)
            for cols in ['orders(id,strategy,stamp,body)','fills(id,cumulative,qty,cost,fee,at)','grants(id,body,stopped)','prefs(id,body)','audit(seq,at,ref,event)','daily(day,bucket,loss)']:
                db.execute('CREATE TABLE '+cols)
            db.close()
            old=d.backup(base)
            db=sqlite3.connect(path)
            db.execute('INSERT INTO orders(id) VALUES (17)')
            db.commit()
            db.close()
            path.with_name('submitted-cloids').write_text('synthetic')
            d.restore(base,old)
            db=sqlite3.connect(path)
            self.assertEqual(db.execute('SELECT count(*) FROM orders').fetchone()[0],1)
            self.assertEqual(path.with_name('submitted-cloids').read_text(),'synthetic')
            db.execute('DROP TABLE grants')
            db.close()
            with self.assertRaises(sqlite3.DatabaseError):
                d.restore(base,old)
            self.assertTrue(path.exists())

if __name__=='__main__': unittest.main()
