# Spec Delta

## Purpose

Defines how often the integration reads the RE200 and how it shares the device's single admin session with the user's app or web UI.

## ADDED Requirements

### Requirement: The RE200 is polled every 5 minutes
The system SHALL read the RE200 on a 5-minute schedule.

#### Scenario: Scheduled read
- **WHEN** 5 minutes have passed since the previous scheduled poll
- **THEN** the system polls the RE200 again

### Requirement: The session is kept alive between polls
While logged in, the system SHALL make one small read every 60 seconds. This read MUST NOT log in or change any readings.

#### Scenario: Idle between polls
- **WHEN** nobody else logs in between two scheduled polls
- **THEN** the second poll reads with the same session and refreshes the readings

#### Scenario: Not logged in
- **WHEN** the system has no session, including during a wait or after a lockout
- **THEN** no keep-alive read is made

#### Scenario: Device unreachable
- **WHEN** a keep-alive read cannot reach the RE200
- **THEN** no wait starts and the next scheduled poll reports the outcome

### Requirement: A taken session is left alone
When a poll, firmware check or keep-alive read finds an established session no longer valid, the system SHALL NOT log in again from polls or firmware checks for 5 minutes from that moment.

#### Scenario: Another login takes the session
- **WHEN** a poll or keep-alive read finds the session taken
- **THEN** no login is attempted and entities keep their last readings

#### Scenario: Wait ends
- **WHEN** the next poll runs 5 minutes or more after the session was found taken
- **THEN** the system logs in and refreshes the readings

#### Scenario: Still unreadable after the wait
- **WHEN** the login or read after the wait fails
- **THEN** entities become unavailable, subject to the device-authentication rules

#### Scenario: Firmware check during the wait
- **WHEN** a firmware check is due during the wait
- **THEN** it reports a failed check without logging in

#### Scenario: Network failure
- **WHEN** the RE200 cannot be reached
- **THEN** no wait starts and the failure is reported as usual

### Requirement: User actions are not delayed
A switch change or Restart requested in Home Assistant SHALL log in immediately, including during the wait.

#### Scenario: Switch during the wait
- **WHEN** the user toggles a switch during the wait
- **THEN** the system logs in, applies the change and refreshes the readings
