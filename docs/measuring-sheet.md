# The measuring sheet

A CSV file that a phone's spreadsheet fills in under the house, and a command that writes what it holds into the spec. It asks for
what [measuring what holds the house up](measuring-supports.md) lists, in the order one walks.

It is a CSV and not a web page because the preview of a local `.html` in the iPhone's Files app runs no JavaScript, and nothing
here may depend on a website or an account. Numbers opens a CSV without a connection and exports one again.

Before measuring a real house, both owners must agree to plain layout data and set `layout = "B"` in
`policy.toml` ([decision 1](owner-decisions.md)). While layout is open or C, `sheet-in` refuses real-house imports.
You can practise with `--house example` and invented readings under any setting.

## There and back

1. On the Mac: `.venv/bin/python -m tools.house sheet --house <id> --posts 12 --beams 3 --braces 4`. The counts are of new ones; what the house has is in the sheet
   already, under its ids. `--unit in` asks in inches. A house that has nothing yet starts with `make new-house ID=<id>`. The sheet
   is `build/sheet-<id>.csv`.
2. AirDrop it to the iPhone, save it to Files (On My iPhone) and open it with Numbers. Do this before you leave: check that it
   opens and that you can type into it. Freezing the first row and the first two columns helps.
3. Under the house, type only in `value`. Leave blank what you could not read. A new id may be renamed (`post-01` to
   `post-north`), on all of its rows.
4. In Numbers: the `...` menu, Export, CSV. AirDrop the result back.
5. On the Mac: `.venv/bin/python -m tools.house sheet-in <the exported file> --house <id>`, then `make check` and `git diff`.

## What becomes of it

- Sizes and heights are written to the element, and each as a [measurement](spec-format.md#evidence-and-measurements) with today's
  date, its `tol` and `method`. Readings of another day: `python3 -m tools.house sheet-in <file> --house <id> --date 2026-05-01`.
- Heights are typed as read from one level line, and written from the house floor: fill in `level-line floor`.
- A new element goes into `spec/measured-<date>.yml`. A value that replaces one is changed where it stands, and the old one is
  kept as a `# replaced:` line in that day's file. Old readings stay. If a file replacement fails, the import tries to restore
  each file it already replaced. If a restore also fails, the import keeps the backup and the error lists its path and
  the file to restore.
- Nothing at all is written unless all of the sheet is good: the message names the row. A second run of the same sheet writes nothing.
  Without `--date`, a value that the latest day's reading already holds is taken as read before and named; give the day to record that
  you measured it again. To correct a typo in a size or height on the day it was made, correct the number by hand on the element,
  in its `ms-` line in that day's file and in the filled sheet. A typo in a place or in the floor line moves more than one number:
  undo what that run wrote (`git`), then run the corrected sheet.
- A house without a level gets `bld-main` and `lv-1` at elevation 0, which only says where its heights count from.

## What it does not do

- `x`, `y` and brace ends take no reading with a `tol`: they are several numbers. Say in `notes` how well you know them.
- A brace is placed between two posts. A knee brace to a beam, a brace outside the faces of the posts, a beam of more than one
  straight piece and porch footings are written [by hand](spec-supports.md). So are `base`, `ties` to anything but the two posts,
  and photos.
- A study needs a floor slab, and the `wind` command outer walls with their rooms. Neither is measured from under the house.
- Do not type where the house is, codes or anything about security. A few such shapes in `notes` are refused, but no program sees
  them all.
