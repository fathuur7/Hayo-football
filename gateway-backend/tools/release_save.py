"""Idempotent embedded-gateway startup; never reset or replace a live club."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

import club_store as store
import player_identity
import player_migration
import player_parameters
import player_affiliations
import player_catalog
import project_info

MARKER = 'release_seed_defaults_20261016_v2'
INHERITED_GAME_ID = 1792089875562211
PROJECT_MARKER = 'efootxi_identity_v1'
BACKUP_LOCK_TIMEOUT = 5.0


class StartupError(RuntimeError):
    """A named startup phase failed; the original save remains in place."""


def _lock_backup_file(stream, *, unlock=False):
    if os.name == 'nt':
        import msvcrt
        # _locking permits a range past EOF, so an empty lock file is enough.
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK if unlock else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN if unlock else fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _backup_lock(backup, *, timeout=None):
    """Serialize publication across processes, without Android-forbidden links.

    Keep the lock file: unlinking it permits a new opener to lock another inode
    while a waiting process still owns the old one. OS locks die with a process.
    """
    timeout = BACKUP_LOCK_TIMEOUT if timeout is None else timeout
    with backup.with_name(backup.name + '.lock').open('a+b') as stream:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _lock_backup_file(stream)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('migration backup is busy; retry startup') from exc
                time.sleep(min(0.05, remaining))
        try:
            yield
        finally:
            _lock_backup_file(stream, unlock=True)


def _check_backup(path):
    # SQLite treats a zero-byte file as a valid empty database. It is not a
    # completed snapshot and must not authorize a migration of the real save.
    with path.open('rb') as stream:
        if stream.read(16) != b'SQLite format 3\0':
            raise ValueError('migration backup failed integrity check')
    check = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        if check.execute('pragma quick_check').fetchall() != [('ok',)]:
            raise ValueError('migration backup failed integrity check')
    finally:
        check.close()


def _sync_backup_directory(directory):
    # Windows does not expose a directory fd usable by os.fsync. Its file data
    # is synced below; the same-directory rename is still atomic there.
    if os.name != 'nt':
        descriptor = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _backup_before_migration(conn, *, revision='1200'):
    """Snapshot committed SQLite state including WAL before changing a save.

    This intentionally does not copy the database file: committed changes may
    still live in its WAL. A completed backup is published atomically and is
    never overwritten by subsequent attempts or concurrent first starts.
    """
    location = next((row[2] for row in conn.execute('pragma database_list') if row[1] == 'main'), '')
    if not location:  # In-memory fixtures have no persistent save to protect.
        return None
    source = Path(location)
    backup = source.with_name(source.stem + '.before-efootxi-' + revision + source.suffix)
    with _backup_lock(backup):
        if backup.exists() or backup.is_symlink():
            # Check under the same lock as rename. Never overwrite the first
            # completed snapshot, or silently replace a damaged older backup.
            _check_backup(backup)
            _sync_backup_directory(backup.parent)
            return str(backup)
        descriptor, temporary_name = tempfile.mkstemp(prefix=backup.name + '.', suffix='.tmp', dir=backup.parent)
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            target = sqlite3.connect(temporary)
            try:
                conn.backup(target)
                if target.execute('pragma journal_mode=delete').fetchone()[0] != 'delete':
                    raise ValueError('migration backup still requires a journal')
            finally:
                target.close()
            _check_backup(temporary)
            with temporary.open('r+b') as stream:
                stream.flush()
                os.fsync(stream.fileno())
            _sync_backup_directory(backup.parent)
            # Android apps cannot create hard links. All publishers take the
            # above process lock, so this atomic rename cannot replace a winner.
            os.rename(temporary, backup)
            _sync_backup_directory(backup.parent)
            return str(backup)
        finally:
            temporary.unlink(missing_ok=True)


def reset_pools(conn):
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    for table in ('managed_consumed', 'managed_draw_receipts', 'draw_receipts'):
        if table in tables:
            conn.execute('delete from "' + table + '"')
    for table in ('agents', 'managed_agents'):
        if not conn.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
            continue
        columns = {r[1] for r in conn.execute('pragma table_info("' + table + '")')}
        if 'json' not in columns:
            continue
        for agent_id, raw in list(conn.execute('select agent_id,json from "' + table + '"')):
            agent = json.loads(raw)
            for key, value in (('use_count', 0), ('acquired_list', [])):
                if key in agent:
                    agent[key] = value
            conn.execute('update "' + table + '" set json=? where agent_id=?', (json.dumps(agent), agent_id))


def _migrate_legacy(conn):
    """Repair presentation defaults once, preserving live acquisition receipts."""
    if store.get_meta(conn, MARKER, '') == '1':
        return False
    conn.execute('BEGIN IMMEDIATE')
    try:
        # Recheck after the writer lock so concurrent first starts cannot reset twice.
        if store.get_meta(conn, MARKER, '') == '1':
            conn.rollback()
            return False
        # Pool/receipt cleanup belongs to a staged seed, never a live boot.
        if store.club_team_id(conn) == 101 and store.stored_uniforms(conn) == store.default_uniforms(50):
            store.set_uniforms(conn, store.default_uniforms(101))
        active = json.loads(store.get_meta(conn, 'ai_division_active_match', 'null'))
        if active and active.get('game_id') == INHERITED_GAME_ID:
            store.set_meta(conn, 'ai_division_active_match', 'null')
        store.set_meta(conn, MARKER, '1')
        store.log_event(conn, 'release_defaults_repaired', {'version': 2})
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise


def migrate(conn, policy=None):
    """Entry point called by the existing embedded_gateway.initialize bridge.

    Each phase commits its own marker in the same transaction as its changes.
    If a later phase fails, a second boot resumes it without replaying earlier
    gifts or identity migration. Never infer a new save from an empty roster.
    """
    if conn.in_transaction:
        raise StartupError('startup requires a clean connection; pending changes were not committed')
    stage = 'card policy'
    try:
        document = player_parameters.validate_policy(
            player_parameters.card_policy() if policy is None else policy)
        if policy is None:
            import special_pools
            document = player_parameters.validate_policy(special_pools.effective_policy(conn,document))
        if not document['cards']:
            raise ValueError('efootxi card policy is missing or empty')
        # Explicit fixture policies stay self-contained. Production startup
        # installs the packaged insert-only definitions before granting cards.
        stage = 'catalog policy'
        catalog_document = player_catalog.load_data() if policy is None else None
        catalog_pending = catalog_document is not None and player_catalog.pending(conn, catalog_document)
        signature = player_migration._signature(document)
        placement_pending = not player_migration.placement_applied(conn)
        legacy_pending = (not player_identity.enabled(conn)
                   or store.get_meta(conn, MARKER, '') != '1'
                   or store.get_meta(conn, PROJECT_MARKER, '') != '1'
                   or store.get_meta(conn, player_migration.MARKER, '') != signature
                   or placement_pending)
        stage = 'affiliation policy'
        affiliation_document = player_affiliations.policy()
        affiliation_pending = player_affiliations.pending(conn, affiliation_document)
        pending = legacy_pending or affiliation_pending
        stage = 'save backup'
        catalog_backup = (_backup_before_migration(conn, revision=player_catalog.BACKUP_REVISION)
                          if catalog_pending else None)
        # Existing test saves may have trained/played for days since the old
        # 1200 snapshot. Preserve a fresh snapshot of that progress before
        # moving the original gift copies, without overwriting the old backup.
        revision = ('main-list-v1' if placement_pending
                    and store.get_meta(conn, player_migration.MARKER, '')
                    else player_affiliations.BACKUP_REVISION if affiliation_pending and not legacy_pending else '1200')
        backup = _backup_before_migration(conn, revision=revision) if pending else None
        stage = 'owned identities'
        identities = player_identity.migrate(conn)
        stage = 'inherited defaults'
        legacy = _migrate_legacy(conn)
        stage = 'project presentation'
        project_info.migrate(conn)
        stage = 'card catalog'
        catalog = (player_catalog.migrate(conn, catalog_document) if catalog_document is not None
                   else {'already_applied': True, 'inserted': 0, 'fixture_policy': True})
        stage = 'player migration'
        players = player_migration.migrate(conn, document)
        stage = 'card affiliations'
        affiliations = player_affiliations.migrate(conn, affiliation_document)
        stage = 'weekly coach catalogue'
        if policy is None:
            import coach_catalog
            coaches = coach_catalog.install(conn)
            stage = 'classified finite card pools'
            import special_pools
            pools = special_pools.install(conn)
            stage = 'Argentina default playing style'
            import starter_team
            starter_style = starter_team.migrate_default_style(conn)
        else:
            coaches = {'already_applied':True,'fixture_policy':True}
            pools = {'already_applied':True,'fixture_policy':True}
            starter_style = {'already_applied':True,'fixture_policy':True}
        if conn.in_transaction:
            raise ValueError('startup migration left a pending transaction')
        stage = 'local gateway addresses'
        import gateway_runtime
        gateway_runtime.install(conn=conn)
        try:
            import web_studio
            web_studio.start_embedded(conn=conn, port=8080)
        except Exception:
            pass
        return {'backup': catalog_backup or backup, 'catalog_backup': catalog_backup,
                'identities': identities, 'legacy': legacy, 'players': players,
                'catalog': catalog, 'affiliations': affiliations, 'coaches':coaches, 'pools':pools,
                'starter_style':starter_style}
    except Exception as exc:
        if conn.in_transaction:
            conn.rollback()
        raise StartupError('efootxi startup [' + stage + ']: ' + str(exc)) from exc


def clean_seed(conn, *, new_test_seed=False):
    """Run only on a staged release copy, never on a production save."""
    if not new_test_seed:
        raise ValueError('seed cleanup requires an explicit staged test copy')
    if conn.in_transaction:
        raise ValueError('finish transaction before seed cleanup')
    reset_pools(conn)
    tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    for table in tables:
        if table == 'events' or table.endswith('_receipts'):
            conn.execute('delete from "' + table + '"')
    for (key,) in list(conn.execute('select key from meta')):
        if key.startswith(('ai_division_', 'pack_')) and (key.startswith('ai_division_') or key.endswith('_purchased')):
            conn.execute('delete from meta where key=?', (key,))
    squad = next((s for s in store.squads(conn)
                  if s.get('squad_id') == store.main_squad_id(conn)), {})
    team = store.base_team_id_of(squad.get('base_team'))
    if team:
        store.set_uniforms(conn, store.default_uniforms(team))
        base = squad['base_team']
        store.set_meta(conn, 'base_team', json.dumps(base[0] if isinstance(base, list) else base))
        store.set_meta(conn, 'base_team_id', str(team))
    store.set_meta(conn, MARKER, '1')
    conn.commit()
