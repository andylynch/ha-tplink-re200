# device-polling Specification

## Purpose

Defines how often the integration reads the RE200 and how it shares the device's single admin session with the user's app or web UI.

## Requirements

### Requirement: The RE200 is polled every 5 minutes
The system SHALL read the RE200 on a 5-minute schedule.

#### Scenario: Scheduled read
- **WHEN** 5 minutes have passed since the previous scheduled poll
- **THEN** the system polls the RE200 again

### Requirement: The session is held only while in use
For each poll, firmware check, switch change and Restart the system SHALL log in, do the work and log out. The system MUST NOT contact the RE200 with a session between these.

#### Scenario: Scheduled poll
- **WHEN** a poll runs
- **THEN** the system logs in, reads and logs out

#### Scenario: Between polls
- **WHEN** the user logs in to the app or web UI between two polls
- **THEN** the system leaves that session alone until its next poll

#### Scenario: Work fails after login
- **WHEN** a read or change fails after a successful login
- **THEN** the system still attempts to log out

#### Scenario: Logout fails
- **WHEN** the work succeeds but logging out fails
- **THEN** the result of the work stands

### Requirement: A session lost during a poll is not taken back
When a poll or firmware check loses its session after logging in (a login challenge, HTTP 401 or 403, or an unreadable reply), the system SHALL NOT log in again for that poll or check.

#### Scenario: Another login during a poll
- **WHEN** a poll loses its session and earlier readings exist
- **THEN** entities keep their last readings and the next scheduled poll logs in again

#### Scenario: Lost during the first read
- **WHEN** a poll loses its session and there are no earlier readings
- **THEN** the poll fails and is retried later

#### Scenario: Lost during a firmware check
- **WHEN** a firmware check loses its session
- **THEN** it reports a failed check

#### Scenario: Network failure
- **WHEN** the RE200 cannot be reached
- **THEN** the failure is reported as usual

### Requirement: User actions are not delayed
A switch change or Restart requested in Home Assistant SHALL log in immediately, and SHALL retry once if the session is lost while doing it.

#### Scenario: Switch change
- **WHEN** the user toggles a switch
- **THEN** the system logs in, applies the change, refreshes the readings and logs out
