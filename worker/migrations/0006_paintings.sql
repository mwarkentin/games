-- Paintings people have shared from Wet Paint (src/paintings.js). The paint and
-- its picture are in R2, under the same id; a row here is what makes a link
-- work. owner is a hash either way: b: and one of a random token its browser
-- made, or a: and the name the accounts Worker gives an account for this alone.
CREATE TABLE paintings (
  id TEXT PRIMARY KEY,
  owner TEXT NOT NULL,
  made INTEGER NOT NULL,
  bytes INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX paintings_owner ON paintings (owner, made);
CREATE INDEX paintings_made ON paintings (made);
