-- Runs right after the SimDB snapshot is restored (docker-entrypoint-initdb.d, alphabetical order):
-- removes personal data, so the container's database holds only the scientific entries.
-- Each step runs only if its table exists: the tables differ between SimDB versions.

DO $$
BEGIN
    -- People subscribed to entries (usernames and e-mail addresses).
    IF to_regclass('public.simulation_watchers') IS NOT NULL THEN
        DELETE FROM simulation_watchers;
    END IF;
    IF to_regclass('public.watchers') IS NOT NULL THEN
        DELETE FROM watchers;
    END IF;

    -- Who uploaded each entry: kept as the neutral value 'itpea'.
    -- In the JSON metadata of the entries (current SimDB versions):
    UPDATE simulations
       SET metadata = jsonb_set(metadata, '{uploaded_by}', '"itpea"'::jsonb)
     WHERE metadata ? 'uploaded_by';
    -- In the separate metadata table of older versions (value: Python pickle, protocol 0, of 'itpea'):
    IF to_regclass('public.metadata') IS NOT NULL THEN
        UPDATE metadata SET value = decode('5669747065610a70300a2e', 'hex') WHERE element = 'uploaded_by';
    END IF;
END
$$;
