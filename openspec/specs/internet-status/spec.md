# internet-status Specification

## Purpose

Defines what the Internet sensor reports from the RE200's own online test.

## Requirements

### Requirement: The Internet sensor follows the RE200's online test
The system SHALL report the online test result as the RE200's web UI reads it: 2 is connected, 1 is still connecting and any other number is disconnected. A failed or unreadable test MUST report unknown without failing the poll.

#### Scenario: Connected
- **WHEN** the online test answers 2
- **THEN** the Internet sensor is on

#### Scenario: Still connecting
- **WHEN** the online test answers 1
- **THEN** the Internet sensor is unknown

#### Scenario: Disconnected
- **WHEN** the online test answers another number, such as 0 or 3
- **THEN** the Internet sensor is off

#### Scenario: Unreadable answer
- **WHEN** the online test fails or does not answer with a number
- **THEN** the Internet sensor is unknown and the other readings are refreshed
