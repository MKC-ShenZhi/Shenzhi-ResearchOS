"""Unify library sources and derive reading status from system memberships.

Legacy status-only collections receive a custom recovery folder. History alone
never creates a collection. PDF blobs and existing custom memberships survive.
"""
from alembic import op
import sqlalchemy as sa

revision = '038_unified_library'
down_revision = '037_merge_usage_translation'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('collection_folders', sa.Column('system_key', sa.Text(), nullable=True))
    op.execute("""UPDATE collection_folders SET system_key = CASE name
        WHEN '想读' THEN 'want_to_read' WHEN '在读' THEN 'reading' WHEN '已读' THEN 'read' END
        WHERE is_default""")
    # Renamed legacy defaults have no reliable semantic key. Preserve them as
    # custom folders instead of guessing which state the user intended.
    op.execute('UPDATE collection_folders SET is_default = false WHERE system_key IS NULL')
    op.create_unique_constraint('uq_collection_folders_user_system_key', 'collection_folders', ['user_id', 'system_key'])
    op.create_check_constraint('ck_collection_folders_system_key', 'collection_folders',
        "(is_default AND system_key IS NOT NULL AND system_key IN ('want_to_read', 'reading', 'read')) OR (NOT is_default AND system_key IS NULL)")
    op.execute("""DO $$
    DECLARE owner text; key text; label text; candidate text; suffix integer;
    BEGIN
      FOR owner IN SELECT user_id FROM collection_folders UNION SELECT user_id FROM collection_user_states
                   UNION SELECT user_id FROM private_papers LOOP
        INSERT INTO collection_user_states(user_id) VALUES (owner) ON CONFLICT DO NOTHING;
        FOREACH key IN ARRAY ARRAY['want_to_read', 'reading', 'read'] LOOP
          IF NOT EXISTS (SELECT 1 FROM collection_folders WHERE user_id = owner AND system_key = key) THEN
            label := CASE key WHEN 'want_to_read' THEN '想读' WHEN 'reading' THEN '在读' ELSE '已读' END;
            candidate := label; suffix := 1;
            WHILE EXISTS (SELECT 1 FROM collection_folders WHERE user_id = owner AND name = candidate) LOOP
              candidate := label || '（系统' || suffix || '）'; suffix := suffix + 1;
            END LOOP;
            INSERT INTO collection_folders(user_id, name, is_default, system_key) VALUES (owner, candidate, true, key);
          END IF;
        END LOOP;
      END LOOP;
    END $$""")

    op.drop_constraint('uq_collection_items_folder_paper', 'collection_items', type_='unique')
    op.drop_index('idx_collection_items_paper', table_name='collection_items')
    op.alter_column('collection_items', 'paper_id', new_column_name='source_id')
    op.add_column('collection_items', sa.Column('source_type', sa.Text(), nullable=False, server_default='platform'))
    op.alter_column('collection_items', 'source_type', server_default=None)
    op.create_unique_constraint('uq_collection_items_folder_source', 'collection_items', ['folder_id', 'source_type', 'source_id'])
    op.create_check_constraint('ck_collection_items_source_type', 'collection_items', "source_type IN ('platform', 'private_upload')")
    op.create_check_constraint('ck_collection_items_source_id', 'collection_items',
        "length(trim(source_id)) > 0 AND (source_type != 'private_upload' OR source_id ~ '^[1-9][0-9]*$')")
    op.create_index('idx_collection_items_source', 'collection_items', ['source_type', 'source_id'])

    # Capture all old facts before replacing status memberships. Explicit read
    # wins, then reading (including any existing visit), then want-to-read.
    # Uncollected history is intentionally not included.
    op.execute("""CREATE TEMP TABLE library_legacy_sources ON COMMIT DROP AS
      SELECT f.user_id, i.source_type, i.source_id, min(i.created_at) AS added_at,
        CASE WHEN max(CASE f.system_key WHEN 'read' THEN 3 WHEN 'reading' THEN 2 ELSE 1 END) = 3
                   OR max(h.read_at) IS NOT NULL THEN 'read'
             WHEN max(CASE f.system_key WHEN 'reading' THEN 2 ELSE 1 END) = 2
                   OR max(h.last_viewed_at) IS NOT NULL THEN 'reading'
             ELSE 'want_to_read' END AS reading_status,
        coalesce(max(h.read_at), min(i.created_at)) AS status_at
      FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
      LEFT JOIN reading_history h ON h.user_id = f.user_id AND h.paper_id = i.source_id
      GROUP BY f.user_id, i.source_type, i.source_id
      UNION ALL
      SELECT p.user_id, 'private_upload', p.id::text, p.created_at,
        coalesce(f.system_key, 'want_to_read'), p.created_at
      FROM private_papers p LEFT JOIN collection_folders f ON f.id = p.folder_id AND f.user_id = p.user_id""")
    op.execute("""INSERT INTO collection_items(folder_id, source_type, source_id, created_at)
      SELECT f.id, 'private_upload', p.id::text, p.created_at
      FROM private_papers p JOIN collection_folders f ON f.id = p.folder_id
      WHERE f.user_id = p.user_id AND f.system_key IS NULL
      ON CONFLICT DO NOTHING""")
    op.execute("""DO $$
    DECLARE owner text; candidate text; suffix integer; recovery_id integer; recovered integer; legacy_row record;
    BEGIN
      FOR owner IN SELECT DISTINCT legacy.user_id FROM library_legacy_sources legacy
        WHERE NOT EXISTS (SELECT 1 FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
          WHERE f.user_id = legacy.user_id AND f.system_key IS NULL
            AND i.source_type = legacy.source_type AND i.source_id = legacy.source_id) LOOP
        recovery_id := NULL; recovered := 0;
        FOR legacy_row IN SELECT legacy.* FROM library_legacy_sources legacy
          WHERE legacy.user_id = owner AND NOT EXISTS (
            SELECT 1 FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
            WHERE f.user_id = owner AND f.system_key IS NULL AND i.source_type = legacy.source_type AND i.source_id = legacy.source_id)
          ORDER BY legacy.added_at, legacy.source_type, legacy.source_id LOOP
          IF recovery_id IS NULL OR recovered >= 100 THEN
            candidate := '未分类（迁移）'; suffix := 1;
            WHILE EXISTS (SELECT 1 FROM collection_folders WHERE user_id = owner AND name = candidate) LOOP
              candidate := '未分类（迁移' || suffix || '）'; suffix := suffix + 1;
            END LOOP;
            INSERT INTO collection_folders(user_id, name, is_default) VALUES (owner, candidate, false) RETURNING id INTO recovery_id;
            recovered := 0;
          END IF;
          INSERT INTO collection_items(folder_id, source_type, source_id, created_at)
            VALUES (recovery_id, legacy_row.source_type, legacy_row.source_id, legacy_row.added_at);
          recovered := recovered + 1;
        END LOOP;
      END LOOP;
    END $$""")
    op.execute("""DELETE FROM collection_items i USING collection_folders f
      WHERE i.folder_id = f.id AND f.system_key IS NOT NULL""")
    op.execute("""INSERT INTO collection_items(folder_id, source_type, source_id, created_at)
      SELECT f.id, legacy.source_type, legacy.source_id, legacy.status_at
      FROM library_legacy_sources legacy JOIN collection_folders f
        ON f.user_id = legacy.user_id AND f.system_key = legacy.reading_status""")
    op.drop_index('idx_private_papers_user_folder_created', table_name='private_papers')
    op.drop_constraint('private_papers_folder_id_fkey', 'private_papers', type_='foreignkey')
    op.drop_column('private_papers', 'folder_id')
    op.create_index('idx_private_papers_user_created', 'private_papers', ['user_id', sa.text('created_at DESC')])
    op.drop_column('reading_history', 'read_at')
    # Old cached profiles were built from history rather than collection state.
    op.execute('DELETE FROM user_interest_profiles')


def downgrade() -> None:
    # The old schema cannot represent multiple folders for one PDF. Refuse a
    # lossy downgrade instead of silently discarding the extra relationships.
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT p.id FROM private_papers p LEFT JOIN collection_items i
        ON i.source_type = 'private_upload' AND i.source_id = p.id::text
        LEFT JOIN collection_folders f ON f.id = i.folder_id AND f.user_id = p.user_id AND f.system_key IS NULL
        GROUP BY p.id HAVING count(f.id) != 1) THEN
        RAISE EXCEPTION 'Cannot downgrade: each private PDF must have exactly one custom folder';
      END IF;
      IF EXISTS (SELECT 1 FROM collection_items i JOIN collection_folders f ON f.id = i.folder_id
        WHERE i.source_type = 'private_upload' AND f.system_key IN ('read', 'reading')) THEN
        RAISE EXCEPTION 'Cannot downgrade: the old schema cannot preserve private PDF reading states';
      END IF;
    END $$""")
    op.add_column('reading_history', sa.Column('read_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("""INSERT INTO reading_history(user_id, paper_id, last_viewed_at, read_at)
      SELECT f.user_id, i.source_id, i.created_at, i.created_at FROM collection_items i
      JOIN collection_folders f ON f.id = i.folder_id WHERE f.system_key = 'read' AND i.source_type = 'platform'
      ON CONFLICT (user_id, paper_id) DO UPDATE SET read_at = EXCLUDED.read_at""")
    op.add_column('private_papers', sa.Column('folder_id', sa.Integer(), nullable=True))
    op.execute("""UPDATE private_papers p SET folder_id = f.id FROM collection_items i
      JOIN collection_folders f ON f.id = i.folder_id
      WHERE i.source_type = 'private_upload' AND i.source_id = p.id::text AND f.user_id = p.user_id AND f.system_key IS NULL""")
    op.alter_column('private_papers', 'folder_id', nullable=False)
    op.create_foreign_key('private_papers_folder_id_fkey', 'private_papers', 'collection_folders', ['folder_id'], ['id'], ondelete='CASCADE')
    op.drop_index('idx_private_papers_user_created', table_name='private_papers')
    op.create_index('idx_private_papers_user_folder_created', 'private_papers', ['user_id', 'folder_id', sa.text('created_at DESC')])
    op.execute("DELETE FROM collection_items WHERE source_type = 'private_upload'")
    op.drop_constraint('uq_collection_items_folder_source', 'collection_items', type_='unique')
    op.drop_constraint('ck_collection_items_source_type', 'collection_items', type_='check')
    op.drop_constraint('ck_collection_items_source_id', 'collection_items', type_='check')
    op.drop_index('idx_collection_items_source', table_name='collection_items')
    op.drop_column('collection_items', 'source_type')
    op.alter_column('collection_items', 'source_id', new_column_name='paper_id')
    op.create_unique_constraint('uq_collection_items_folder_paper', 'collection_items', ['folder_id', 'paper_id'])
    op.create_index('idx_collection_items_paper', 'collection_items', ['paper_id'])
    op.drop_constraint('ck_collection_folders_system_key', 'collection_folders', type_='check')
    op.drop_constraint('uq_collection_folders_user_system_key', 'collection_folders', type_='unique')
    op.drop_column('collection_folders', 'system_key')
    op.execute('DELETE FROM user_interest_profiles')
