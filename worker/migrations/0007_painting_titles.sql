-- What a shared painting is called (src/paintings.js), from its own heading, for
-- the list of someone's links and for link previews. Empty if it has no title,
-- as every painting shared before this has none.
ALTER TABLE paintings ADD COLUMN title TEXT NOT NULL DEFAULT '';
