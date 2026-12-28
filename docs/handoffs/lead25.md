# Local build review

This tree combines the Sprint 22 local service and the separate Sol receiver changes. Run `rtk python3.12 -B tools/check_shared_install.py` to test a temporary install. Run `rtk python3.12 -B -m unittest discover -s tests` and `rtk python3.12 -B -m unittest test_candidate test_lookup` for the source suite.

Before adoption, a fresh reviewer should check the parent comparison inside the write transaction, cost of duplicate diff planning, and the single-account trust boundary. An expired grant does not deduplicate a subsequent CLI invocation. Source listing currently paginates after loading the visible data. Keep these limitations explicit. Keep this implementation separate from the pending independent Sprint 23 checkout.
