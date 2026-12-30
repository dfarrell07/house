"""Walks along the links between elements, given as id -> the ids next to it one way."""


def target(items, ref, *kinds):
    """`ref` when it names an element of one of these kinds in an index, else None, whatever it is."""
    return ref if isinstance(ref, str) and ref in items and items[ref][0] in kinds else None


def reach(links, start, closed=None):
    """`start` and everything the links lead to from it, nearest first, without going through `closed`."""
    queue = [start] if start != closed else []
    seen = {closed, *queue}
    for at in queue:
        for to in links.get(at, []):
            if to not in seen:
                seen.add(to)
                queue.append(to)
    return queue


def turned(links):
    """The links the other way."""
    back = {}
    for eid, near in sorted(links.items()):
        for to in near:
            back.setdefault(to, []).append(eid)
    return back


def circles(links):
    """Ways round that come back to where they start, each from its smallest id, no two with an id in common. There is at least one when
    there is any; mending it may bring another to light."""
    out, told, done = [], set(), set()
    for start in sorted(links):
        path, todo = {}, [] if start in done else [(start, iter(links[start]))]
        while todo:
            at, rest = todo[-1]
            path[at] = None
            to = next(rest, None)
            if to is None:
                done.add(at)
                del path[at]
                todo.pop()
            elif to in path:
                loop = list(path)[list(path).index(to):]
                if told.isdisjoint(loop):
                    told.update(loop)
                    first = loop.index(min(loop))
                    out.append(loop[first:] + loop[:first])
            elif to in links and to not in done:
                todo.append((to, iter(links[to])))
    return out
