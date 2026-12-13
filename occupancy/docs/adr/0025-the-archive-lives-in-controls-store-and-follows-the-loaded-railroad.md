# The archive lives in control's store and follows the loaded railroad

Resolves [#78](https://github.com/rails49/occupancy-service/issues/78).

An occupancy service takes one archive and one camera. Before #78, an archive
reached a box only by a shell: copy a folder to the box, set the archive's
path, restart the service. The archive was made on the
[cloud page](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md),
which cannot write to a box
([org ADR-0024](https://github.com/rails49/.github/blob/main/docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md)
rule 3), so it passed through the person's device. Nothing backed up an
archive edited on the box.

An archive for a box has to be made from the box's camera. Its sensors,
calibration and drift reference are in that camera's pixels and pose
([rails49/occupancy#381](https://github.com/rails49/occupancy/issues/381)).

This has run on a layout box, a 2018 Mac mini with a USB camera:

- An archive was made on the box's
  [service page](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md)
  and has been in use there since November 2026.
- On 2026-12-09 the store was backed up, one sensor in the archive's manifest
  was renamed, the store was restored to the earlier backup, and the railroad
  was loaded again. The manifest came back byte for byte as backed up. The
  service opened the archive again with no restart and reported the sensor
  under its old name. All eight trains kept their blocks.

## Decision

1. **One archive per railroad.** It is made and edited on the box's service
   page, from the box's own camera. Nothing uploads an archive made
   elsewhere. One reaches a box only by hand.
2. **The archive lives in control's store.** The store's backup commits the
   store's folder, so its backup, push and restore carry the archive with the
   railroad's documents. control is not changed for it.
3. **control does nothing with archives.** Copying a railroad brings no
   archive, and deleting one leaves its archive in place, where the backup
   keeps it.
4. **The service opens the archive of the loaded railroad.** It is given a
   path pattern that holds the railroad's name, and a profile names the topic
   that says which railroad is loaded, so the code that opens the archive
   names no controller. A railroad loaded again opens its archive again, and
   this is how a restore reaches the service.
5. **The service runs with no archive when there is none.** It publishes no
   L1 and still serves frames, and the service page makes the railroad's
   first archive from them.

The path pattern and the profile's fields are in the README's
[Run](../../service/README.md#run), [Profile files](../../service/README.md#profile-files) and
[Box](../../service/README.md#box). What the service answers with no archive, and how
a page creates one, are in LIVE.md's [No archive](../../service/LIVE.md#no-archive)
and [Creating an archive](../../service/LIVE.md#creating-an-archive).

## Consequences

- The store's backup is the archive's copy. The service page's download is
  for a corpus submission or for the cloud page.
- A copied railroad starts with no archive. Giving it the same one is done by
  hand, by copying the archive's folder in the store. The two then share an
  `id`, which does no harm on a box, where one railroad is loaded at a time. A
  corpus submission of both is refused for the shared `id`.
- Until the railroad is loaded again after a restore, the service keeps the
  archive it has, and a page holding the older copy is refused on its next
  save.

## Considered

- **Several archives on the service, picked on the page.** The service takes
  one archive and one camera, and the loaded railroad already says which one
  is wanted.
- **Archives as documents in control's store,** loaded as railroads are. It
  ties the service to control. The service is given a path and names no
  controller
  ([rails49/.github#60](https://github.com/rails49/.github/issues/60)).
- **An upload on the box's page**
  ([rails49/occupancy#380](https://github.com/rails49/occupancy/issues/380),
  closed as not planned). An archive made elsewhere is not in the box
  camera's pixels and pose.
- **A backup of the service's own.** Not wanted: an archive in the store's
  folder is backed up with no new code.
