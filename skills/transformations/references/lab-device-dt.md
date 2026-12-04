# Lab device integration — a DT in BOTH directions

When integrating with a lab analyser or device vendor, or a generic ASTM-over-HL7 bridge, even directions that look like passthrough usually need a DT. The DT is rarely "translate ADT vendor format to ADT canonical" — it's "snap the vendor's HL7 to the receiver's expectations", which often differ from the standard.

Common patterns observed across customer projects:

- **Field truncation**: the sender emits `MSH-7` as `YYYYMMDDHHMMSS.fff`; the receiver (typically an EMR) rejects the millisecond variant and wants `YYYYMMDDHHMMSS`. Truncate in the DTL.
- **Segment re-ordering**: the receiver keys on segment position. E.g. `SAC` (Specimen And Container) must come **after** `PV1` for one vendor, **before** for another. Re-order in the DTL with explicit segment iteration.
- **Field copying between segments**: the receiver's primary key is in a non-standard field (`PID-2` and `PID-9` copying a technique code carried in `OBR-4` by the vendor). Copy explicitly.

Do **not** assume "vendor A → vendor B" is passthrough without inspecting actual payloads in production. Build the DT per direction, with tests, and check it during commissioning — silent mis-parse is a frequent failure mode.
