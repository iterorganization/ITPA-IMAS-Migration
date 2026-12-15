-- Runs right after the SimDB snapshot is restored (docker-entrypoint-initdb.d, alphabetical order):
-- removes personal data, so the container's database holds only the scientific entries.

-- People subscribed to entries (usernames and e-mail addresses).
DELETE FROM simulation_watchers;
DELETE FROM watchers;

-- Who uploaded each entry: kept as the neutral value 'itpea', in both places SimDB stores it.
UPDATE simulations
   SET metadata = jsonb_set(metadata, '{uploaded_by}', '"itpea"'::jsonb)
 WHERE metadata ? 'uploaded_by';
UPDATE metadata                      -- value is a Python pickle (protocol 0) of the string 'itpea'
   SET value = decode('5669747065610a70300a2e', 'hex')
 WHERE element = 'uploaded_by';
