-- PROJ-185: one spelling rule for all archive searches. Idempotent, no data is changed.
-- alice.fold_search(text) returns the lower-case text without accents; if it contains ä/ö/ü, followed by the spelling
-- with ae/oe/ue ("Müller" -> "muller mueller"). A filter looks for the same spellings of the typed term
-- (alice-search-tools: app/fold.py), so Müller = Mueller = Muller, but Mueller <> Muller.
-- Needs the contrib extension unaccent (trusted since PostgreSQL 13; otherwise create it as superuser first).
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;

CREATE OR REPLACE FUNCTION alice.fold_search(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE WHEN f.b = f.e THEN f.b ELSE f.b || ' ' || f.e END
    FROM (SELECT lower(public.unaccent(normalize(t, NFC))) AS b,
                 lower(public.unaccent(replace(replace(replace(lower(normalize(t, NFC)), 'ä', 'ae'), 'ö', 'oe'), 'ü', 'ue'))) AS e) f
$$;
