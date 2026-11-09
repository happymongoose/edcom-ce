"""Add optional derived previews; never rewrite original public images."""
def run(db):
    db.execute('''alter table image_library
        add column if not exists width integer,
        add column if not exists height integer,
        add column if not exists bytes bigint,
        add column if not exists thumbnail text,
        add column if not exists filename text''')
    db.execute('update image_library set filename=name where filename is null')
