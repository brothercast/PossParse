from sqlalchemy import create_engine, text

engine = create_engine('postgresql://possparse:sspec@localhost:5432/speculate')
with engine.connect() as conn:
    conn.execute(text("ALTER TABLE cos ADD COLUMN diagnostics JSONB DEFAULT '{}'"))
    conn.commit()
    print("Migration successful")
