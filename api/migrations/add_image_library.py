"""Customer-scoped image metadata; existing public files and URLs are unchanged."""
def run(db):
    db.execute("""
        create table if not exists image_library (
            cid text not null references companies(id) on delete cascade,
            key text not null,
            name text not null,
            category text not null default 'Uncategorized',
            tags text[] not null default '{}',
            archived boolean not null default false,
            created_at timestamptz not null default now(),
            updated_at timestamptz not null default now(),
            primary key(cid,key)
        );
        create index if not exists image_library_browse_idx on image_library(cid,archived,updated_at desc,key);
        create table if not exists image_library_imports (
            cid text not null references companies(id) on delete cascade,
            source text not null,
            last_id text not null default '',
            complete boolean not null default false,
            primary key(cid,source)
        );
    """)
