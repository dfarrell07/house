# Panels

What every kind shares, such as ids, units and `status`, is in [spec-format.md](spec-format.md).

A panel holds breakers, each breaker is a circuit, and a device names the circuit it is on. A subpanel is fed by a breaker of another
panel: its feeder.

```yaml
panels:
  - {id: pnl-main, main: 100 A, voltage: 240 V, spaces: 20}
  - {id: pnl-shop, name: Workshop, main: 60 A, voltage: 240 V, spaces: 8, fed_from: cir-shop}
circuits:
  - {id: cir-shop, panel: pnl-main, breaker: 60 A, voltage: 240 V, poles: 2, slots: [6, 8]}      # the feeder of the workshop
  - {id: cir-saw, panel: pnl-shop, breaker: 20 A, voltage: 120 V, slots: [1], traced: all}
  - {id: cir-bench, panel: pnl-shop, breaker: 20 A, voltage: 120 V, slots: [3], traced: some, shares_neutral: [cir-saw]}
  - {id: cir-lamps, panel: pnl-shop, breaker: 15 A, voltage: 120 V, slots: [5a], traced: none}      # two small breakers in one slot
  - {id: cir-extra, panel: pnl-shop, breaker: 15 A, voltage: 120 V, slots: [5b], traced: spare}
devices:
  - {id: dev-outlet, room: rm-office, circuit: cir-saw, also_fed_by: [cir-bench]}      # each half on a breaker of its own
```

- `main` is the panel's main breaker, or for a panel with main lugs only the breaker that feeds it. `voltage` is its supply: the
  full 240 V of a US split-phase service, not the 120 V of one leg.
- `fed_from` names the circuit that feeds a subpanel, or only the other panel while nobody has written down that breaker.
- `also_fed_by` lists what else brings power. For a device: more circuits that are live in it, as in a split outlet, or a
  dishwasher and a disposal behind one plate. Its `load` counts on its `circuit` only. For a panel: another circuit or panel, or
  the generator, battery or solar inverter itself, written as a device or equipment and not as the breaker of that panel through
  which it comes in.
- `spaces` is how many single-pole breakers it can hold, so a slot that takes a tandem breaker counts as two. A circuit names its
  `panel`, and its `poles` is how many spaces its breaker takes: when left out, as many as it has `slots`, else 1; 4 for a European
  three-phase breaker that switches the neutral too.
- `slots` are the numbers printed beside the breaker, two for a US two-pole one. Where only one is printed for a wider breaker, as on
  many European panels, write that one and the `poles`. Half a slot has a letter: the breakers of a tandem are in `[7a]` and `[7b]`,
  those of a quad in `[7a]`, `[7b, 9a]` and `[9b]`.
- `traced` says how much of what the breaker feeds is known: `all`, `some`, `none` (nobody has followed the wires, so a device on it
  comes from the label or from memory) or `spare` (it feeds nothing).
- `shares_neutral` lists other circuits that use the same neutral wire. Say it on one of them; it shows on all, so of three circuits on
  one neutral, one may name both others, or each the next. In an old house one may be on another panel.
- Write a US two-pole circuit as 240 V also when it feeds two 120 V halves, else its utilisation is doubled.
- Not described: GFCI and AFCI breakers and outlets and what they protect, the size and metal of the wires, grounding, and that a
  transfer switch lets in only one source. Write what you see in `notes`. A disconnect outside is a panel with one circuit.
- `make check` refuses circuits that take more than `spaces`, a slot with a higher number than that (leave `spaces` out of a panel whose
  numbers go on from another), two breakers in one slot at the same time, `slots` that do not match the `poles`, a `spare` with
  something on it, and a panel that in the end feeds itself. It knows no electrical code: whether a breaker fits its wire is for an
  electrician.

`make show` says where to turn off a device, a circuit or a panel, and lists what is in the slots of a panel:

```text
$ make show ID=dev-printer HOUSE=example
turn off at: cir-12 (slot 1 of pnl-office, Office panel, rm-office)
  turn off cir-13 (slot 3 of pnl-office, Office panel, rm-office, not traced) too: it shares a neutral with cir-12
or further up: cir-office (slots 2, 4 of pnl-main, Main panel)
```

Below each breaker stands what else must be off when you turn off that one: here `cir-office` turns off both circuits. Each other
circuit, generator or battery that feeds something behind the breaker is named there too.

```text
$ make show ID=pnl-office HOUSE=example
turn off at: cir-office (slots 2, 4 of pnl-main, Main panel)
slot 1: 15 A, cir-12 (Office outlets), feeds dev-printer, partly traced, shares a neutral with cir-13
slot 3: 15 A, cir-13 (Office lights), not traced, shares a neutral with cir-12
slot 4: 15 A, cir-14, spare
nothing written about slots 2, 5 to 8
```

A field that `make check` refuses is not used: the first line then names it, whichever circuit it is on. The last line counts from
1 to `spaces`, or to the highest slot written when `spaces` is left out, and names the empty half of a slot, as in `5b`. A panel
for tandem breakers has fewer slots than spaces, so there it may name some that do not exist.

In a US panel (240 V, with circuits of 120 V on it) each row is on the other leg than the row above: 1 and 2 on one, 3 and 4 on the other,
5 and 6 on the first again, and both halves of a slot on the same. Two circuits that share a neutral belong on two legs, since on one
their currents add up on that wire instead of cancelling out. `make show` of a circuit or a panel names those that are likely on one leg,
and a breaker of 240 V whose two slots are. Where 2 is under 1 and not beside it, it goes by that as soon as two breakers of 240 V have two
such numbers and none has two like 1 and 3. A single one may be a mistake: it names that breaker, and no shared neutrals.
`make check` does not refuse this: panels differ, as some take a narrow breaker of 240 V in one slot, and a mistake that is there is worth
writing down.

**This does not make a wire safe to touch.** The label of a breaker can be wrong, and so can this list. It knows only what is
written: a second breaker, a borrowed neutral or a generator that nobody wrote down is not in it, and it does not say so. Two
circuits that share a neutral must both be off, since the current of either comes back on that one wire. Turn the breaker off,
then test every wire with a meter that you have just tried on a live one, before you touch anything. When in doubt, call an
electrician.

Derived, for a circuit and for a panel: `load`, all the written `load`s of the devices on it, for a panel also on every panel it
feeds; `capacity`, breaker or `main` times `voltage`, in VA; and `utilisation`, load over capacity. This is connected load, as if
everything ran at once, not a demand-load calculation, and a device without a `load` or a circuit without a `panel` adds nothing.
The feeder of a subpanel carries all that is on it, and the panels above count that once. A balanced three-phase panel or circuit
written with the voltage between its phases (400 V) carries 1.73 times the `capacity` shown.

## An appliance

What it draws and when its warranty ends is on its `devices` element (`equipment` for a boiler and the like). Its maker, model and size
are a `products` record, which a piece of furniture ties to it; that piece is also what a plan draws. The manual is a file in your
own store: a `media` element holds its fingerprint and what it is `of`.

```yaml
devices:
  - {id: dev-washer, name: Washing machine, room: rm-kitchen, circuit: cir-07, load: 2200 W, warranty_until: 2029-05-31}
products:
  - {id: pd-washer, maker: Example, model: WM 100, width: 60 cm, depth: 60 cm, height: 85 cm, source: data sheet, checked: 2027-06-01}
furnishings:
  - {id: fur-appliance, room: rm-kitchen, form: appliance, at: [2 m, 0.5 m], product: pd-washer, device: dev-washer}
media:
  - {id: med-washer, form: manual, taken: 2027-06-01, of: [dev-washer], sha256: 60303ae22b998861bce3b28f33eec1be758a213c86c93c076dbe9f558c11c752}
```

`make show ID=dev-washer` then names the piece and the manual, and `make show ID=fur-appliance` the product. In a real house the product
and the `device` of a piece wait for `furnishing_detail` ([furniture](spec-format.md#furniture)).
