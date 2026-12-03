# device-authentication Specification

## Purpose

Defines how the integration reacts when the RE200 refuses a login, so that the user is asked for a password only when the password is really wrong.

## Requirements

### Requirement: Refused logins are classified by the device's reply
The system SHALL treat a refused login as a wrong password only when the RE200's reply identifies it as one: sub-code 6, or sub-code 3 or 5 with a failed-attempt count above zero. Every other refusal MUST be treated as temporary.

#### Scenario: Wrong password reply
- **WHEN** a login is refused with sub-code 6
- **THEN** the refusal counts as a wrong password

#### Scenario: Device busy
- **WHEN** a login is refused with sub-code 0
- **THEN** the poll fails as a temporary error, no reauthentication starts, and the next scheduled poll tries again

#### Scenario: Unrecognised or unreadable reply
- **WHEN** a login is refused with an unknown sub-code or a reply that cannot be read
- **THEN** the refusal is treated as temporary and the error shown includes any status codes received

### Requirement: Reauthentication needs repeated wrong-password replies
The system SHALL start reauthentication only after 3 consecutive polls are refused as a wrong password. A successful login or any other outcome MUST reset the count. The count MUST survive setup retries.

#### Scenario: Single rejection
- **WHEN** one poll is refused as a wrong password and the next succeeds
- **THEN** no reauthentication starts and entities become available again

#### Scenario: Password changed
- **WHEN** 3 consecutive polls are refused as a wrong password
- **THEN** reauthentication starts

#### Scenario: Wrong password at startup
- **WHEN** the integration is starting and the stored password is refused on 3 consecutive setup attempts
- **THEN** reauthentication starts

### Requirement: Only polling starts reauthentication
Writes and firmware checks that are refused at login MUST report a failure without starting reauthentication.

#### Scenario: Switch toggled while refused
- **WHEN** the user toggles a switch and the login is refused
- **THEN** the action fails with an error and no reauthentication starts

### Requirement: Lockout pauses login attempts
After the RE200 reports a login lockout (sub-code 1), the system SHALL make no login attempt for 10 minutes and MUST NOT start reauthentication because of it.

#### Scenario: Locked out
- **WHEN** a login is refused with sub-code 1
- **THEN** polls during the next 10 minutes fail as temporary without contacting the login endpoint

#### Scenario: Pause ends
- **WHEN** 10 minutes have passed since the lockout reply
- **THEN** the next poll attempts to log in
