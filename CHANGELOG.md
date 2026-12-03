## V1.0.13 (2026-12-03)
- Production Range Settings no longer uses owner-transient / modal grab; supports switching to other applications.
- Reopen existing settings dialog, explicit cancel/ESC/X, correct cleanup, prevent starting inspection with unsaved settings dialog.
- Added daily GUI_Diagnostics logs, Tk callback exception recording, focus/map/close events, and heartbeat watchdog (without Tk calls from worker thread).
- Existing optical, label, LED, FXS, LAN and production report logic retained.
- Validation: 57 pytest cases in Linux virtual display; Win11 interactive verification pending.

## V1.0.12 (2026-12-02)
- Correct Step 2 Power LED instruction from BLUE solid to GREEN solid.
- Update LED Functional expected criteria in normal and early-failure test records to Power green solid at O5.
- Keep LED Step 1 Power green ON, Phone LED blinking, PON green solid, FXS, and all other functional rules unchanged.
- No device-write action added.

# Changelog

## V1.0.9
- Added validated key=value Production Data TXT import, lot activation, SHA-256 snapshots and active-lot display.
- Manual and TXT modes; immutable run-level lot snapshot, no automatic test-standard overrides.
- All Tests expanded with customer PO, BOM, MO, IP, profile and SN/MAC ranges.
- Master Production Info and Lot History generated from completed run records; Summary now stores numeric totals rather than formula-only cached blanks.
- Added import failure protection, production-lot mismatched IP/FW blocking, and in-test lot-switch prevention.
- Retained V1.0.8 HTTP, Telnet, WAN, LED, O5, Tx-power, FAIL UI, report and log logic.

## V1.0.11 (2026-11-17)
- Remove 15 mostly empty production-detail columns from `All Tests`; keep LAN1 and FXS actual inspection results.
- Keep production lot details under `Production Info` and `Lot History`, preserving per-run Production Data snapshots.
- Migrate older wide Master Record files by matching column headers rather than copying cells by fixed position.
- Retain existing `All Tests` attempt history and Retest No. values when converting.
- Preserve Summary's directly calculated PASS/FAIL/REVIEW/ERROR numbers.
- No changes to HTTP login, LAN1 10G, FXS, Telnet BID, ONU O5, Tx Power, or FQC judgment rules.
- HTTP timeout caused by a disconnected network cable remains a connectivity/fixture error, not a DUT failure.

# Changelog

## V1.0.9
- Added validated key=value Production Data TXT import, lot activation, SHA-256 snapshots and active-lot display.
- Manual and TXT modes; immutable run-level lot snapshot, no automatic test-standard overrides.
- All Tests expanded with customer PO, BOM, MO, IP, profile and SN/MAC ranges.
- Master Production Info and Lot History generated from completed run records; Summary now stores numeric totals rather than formula-only cached blanks.
- Added import failure protection, production-lot mismatched IP/FW blocking, and in-test lot-switch prevention.
- Retained V1.0.8 HTTP, Telnet, WAN, LED, O5, Tx-power, FAIL UI, report and log logic.

