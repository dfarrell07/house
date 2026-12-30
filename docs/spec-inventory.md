# Inventory

What is stored where: `containers` (a shelf, drawer or box) and `items`. Both are sealed kinds, so a real house's inventory exists
only inside a sealed bundle; the fictional one in `fixtures/example/inventory/` is the only plain copy allowed. `in` names a room,
a piece of furniture or a container, to any depth: a shelving unit is furniture, a shelf a container with `fixed: true`, and a box
sits on the shelf. Without an `in` that exists a thing is unplaced; nothing is deleted with its holder. An item has a `count` (1
when left out; 0 is used up), `tags`, `length`, `ends` and `props` (name and value). `out` marks a loan and keeps `in`. Ids are
short and random, to write on a box.

```sh
make inv HOUSE=example ARGS="find hdmi"          # with where each one is
make inv HOUSE=example ARGS="ls fur-shelving --tree"
make inv HOUSE=example ARGS="where it-d8p6"
make inv HOUSE=example ARGS="add item 'DisplayPort cable' --in box-k7q3 --count 1 --length '2 m'"
make inv HOUSE=example ARGS="mv it-w4n7 --to box-k7q3"
make inv HOUSE=example ARGS="--state kitchen-reno ls --unplaced"   # what would lose its place in a planned state
```

Also `count ID +2`, `lend ID --to WHO`, `return ID`, `rm ID` (the id is retired) and `check`. make expands `$` in `ARGS`, so write
`$$` for a dollar sign. A state only looks: a plan cannot move the things themselves yet.

A real house's inventory opens once the house has taken a template release with the `inventory` bundle (v0.5.5 or later); until
then the command refuses. It also refuses while an agent runs, and agents never open it ([decisions.md](decisions.md)). Something
in a safe goes in a container you name for it.
