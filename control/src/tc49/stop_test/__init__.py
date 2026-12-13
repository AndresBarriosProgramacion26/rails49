"""The stop test: a program a maintainer runs from a checkout of control, with
`uv run stop-test`, to measure where a train stops past a block's far sensor
(rails49/.github#90).

It takes a train on a throttle, with the railroad in `manual`, drives it back
and forth between two joined blocks, and after each stop asks
occupancy-service how far past the far sensor the train stands. It writes a
CSV of the runs and a Markdown summary.

It is not an app: no container, no compose entry and no `__main__`. It is a
client of the broker, as `tc49 readings` is, and imports `tc49.lib` and
itself only.
"""
