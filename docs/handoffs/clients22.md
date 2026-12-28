# Sprint 22 shared server integration test

Run `rtk python3.12 -m unittest tests.test_shared22 -v` from the Sprint 22 tree. The test uses a fresh local workspace and two independent stdio MCP client processes connected to one Unix server. It checks exact revision and content across clients, a denied reader submission with no source created, denial of a restricted source, SIGTERM cleanup, and persistence across a full server restart.

The fixture is synthetic and uses the local CLI's workspace initialization, reader grant, and source restriction. The test covers the local deployment path. The independent engineering handoff and benchmark evaluations are separate Sprint 22 milestones.

The first run reached the launch step after initializing and seeding the workspace. It stopped because the CLI parser did not yet include `serve`. The integration owner will rerun the test against the launcher and connector.

Integration close. The completed launcher passed all four tests from source and via the locally installed wheel.
