-- FightWhen "Who wins?" picks. Safe to run again: it only creates what's missing.
CREATE TABLE IF NOT EXISTS picks (
  fid    TEXT NOT NULL,
  device TEXT NOT NULL,              -- salted hash of a random id kept in the fan's browser
  side   TEXT NOT NULL CHECK (side IN ('a', 'b')),
  ts     INTEGER NOT NULL,
  PRIMARY KEY (fid, device)
);
CREATE TABLE IF NOT EXISTS hits (    -- picks per connection per hour, for the rate limit
  k    TEXT PRIMARY KEY,             -- salted hash; raw IPs are never stored
  hour INTEGER NOT NULL,
  n    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
