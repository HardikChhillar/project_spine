"""One SQLite file. `tx()` is a write transaction: everything inside it is saved together, or not at all."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from backend import ROOT

SCHEMA = """
create table if not exists users(
  id integer primary key, username text not null unique collate nocase, name text not null, role text not null,
  salt blob not null, pw_hash blob not null, active integer not null default 1, created_at text not null);
create table if not exists sessions(
  token_hash text primary key, user_id integer not null references users(id), expires_at text not null);
create table if not exists projects(
  id integer primary key, name text not null, code text not null default '', client text not null default '',
  location text not null default '', description text not null default '',
  created_by integer not null references users(id), created_at text not null);
create table if not exists boq_state(
  project_id integer primary key references projects(id), rev integer not null, body text not null);
create table if not exists boq_undo(
  id integer primary key, project_id integer not null references projects(id), action text not null, before text not null);
create table if not exists places(
  project_id integer primary key references projects(id), body text not null);
create table if not exists designs(
  id integer primary key, project_id integer not null references projects(id), version integer not null, label text not null,
  origin text not null, body text not null, created_by integer not null references users(id), created_at text not null, unique(project_id, version));
create table if not exists products(
  id text primary key, body text not null, created_by integer not null references users(id), created_at text not null);
create table if not exists sketches(
  project_id integer primary key references projects(id), name text not null, reading text not null, created_at text not null);
create table if not exists approvals(
  id integer primary key, project_id integer not null references projects(id), action text not null, title text not null,
  payload text not null, status text not null default 'pending', requested_by integer not null references users(id),
  requested_at text not null, decided_by integer references users(id), decided_at text, reason text not null default '');
create unique index if not exists one_pending on approvals(project_id, action) where status = 'pending';
create table if not exists boq_snapshots(
  id integer primary key, project_id integer not null references projects(id), version integer not null,
  checksum text not null, body text not null, approval_id integer not null references approvals(id),
  created_at text not null, unique(project_id, version));
create table if not exists schedules(
  project_id integer primary key references projects(id), body text not null);
create table if not exists vendors(
  id integer primary key, name text not null unique collate nocase, phone text not null default '', email text not null default '',
  note text not null default '', created_at text not null);
create table if not exists orders(
  id integer primary key, project_id integer not null references projects(id), number text not null, vendor_id integer not null references vendors(id),
  due text not null default '', lines text not null, status text not null default 'open', created_by integer not null references users(id),
  created_at text not null, unique(project_id, number));
create table if not exists photos(
  id integer primary key, project_id integer not null references projects(id), file text not null, kind text not null, taken text not null,
  caption text not null default '', body text not null, source text not null, created_by integer references users(id), created_at text not null);
create table if not exists deliveries(
  id integer primary key, project_id integer not null references projects(id), order_id integer not null references orders(id), day text not null,
  body text not null, verdict text not null, created_by integer not null references users(id), created_at text not null);
create table if not exists alerts(
  id integer primary key, project_id integer not null references projects(id), vendor_id integer not null references vendors(id),
  delivery_id integer not null references deliveries(id), message text not null, status text not null default 'open', log text not null default '[]', created_at text not null);
create table if not exists dprs(
  id integer primary key, project_id integer not null references projects(id), day text not null, status text not null default 'draft', body text not null,
  percent real, created_by integer not null references users(id), updated_at text not null, unique(project_id, day));
create table if not exists budgets(
  project_id integer primary key references projects(id), body text not null);
create table if not exists quotes(
  id integer primary key, project_id integer not null references projects(id), vendor_id integer not null references vendors(id), material text not null, base text not null,
  unit text not null, per real not null, rate integer not null, gst text not null, valid text not null default '', source text not null default '',
  created_by integer not null references users(id), created_at text not null);
create table if not exists bills(
  id integer primary key, project_id integer not null references projects(id), order_id integer not null references orders(id), number text not null, day text not null,
  body text not null, status text not null default 'entered', certified integer, note text not null default '', created_by integer not null references users(id), created_at text not null);
create table if not exists payments(
  id integer primary key, project_id integer not null references projects(id), bill_id integer not null references bills(id), day text not null, amount integer not null,
  how text not null, reference text not null default '', created_by integer not null references users(id), created_at text not null);
create table if not exists snags(
  id integer primary key, project_id integer not null references projects(id), place text not null, what text not null, photo_id integer references photos(id),
  status text not null default 'open', log text not null default '[]', created_by integer not null references users(id), created_at text not null);
create table if not exists documents(
  id integer primary key, project_id integer not null references projects(id), kind text not null, name text not null, file text not null, sha text not null, size integer not null,
  pages integer not null, unread integer not null, created_by integer not null references users(id), created_at text not null);
create table if not exists document_text(
  document_id integer not null references documents(id) on delete cascade, page integer not null, text text not null);
create table if not exists checklist(
  project_id integer not null references projects(id), kind text not null, needed integer not null, reason text not null default '', primary key(project_id, kind));
create table if not exists handovers(
  id integer primary key, project_id integer not null references projects(id), checksum text not null, body text not null, approval_id integer not null references approvals(id), created_at text not null);
create table if not exists findings(
  id integer primary key, project_id integer not null references projects(id), photo_id integer not null references photos(id), kind text not null, label text not null, count integer not null,
  body text not null, status text not null default 'new', decided_by integer references users(id), created_at text not null);
create table if not exists audit(
  seq integer primary key, project_id integer, actor_id integer, actor text not null, action text not null,
  payload text not null, previous_hash text not null, hash text not null, created_at text not null);
create trigger if not exists audit_no_update before update on audit begin select raise(abort, 'audit is append-only'); end;
create trigger if not exists audit_no_delete before delete on audit begin select raise(abort, 'audit is append-only'); end;
"""


def data_dir() -> Path:
    return Path(os.environ.get("BUILD_DATA_DIR") or ROOT / "data")


def uploads_dir() -> Path:
    d = data_dir() / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(data_dir() / "app.db", timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys=on")
    return con


def init() -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    con = connect()
    try:
        con.execute("pragma journal_mode=wal")
        con.executescript(SCHEMA)
        if "extra" not in {r["name"] for r in con.execute("pragma table_info(orders)")}:  # databases made before Procurement
            con.execute("alter table orders add column extra text not null default '{}'")
    finally:
        con.close()


@contextmanager
def read() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
    finally:
        con.close()


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        con.execute("begin immediate")
        yield con
        con.execute("commit")
    except BaseException:
        if con.in_transaction:
            con.execute("rollback")
        raise
    finally:
        con.close()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
