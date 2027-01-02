## ADDED Requirements

### Requirement: Shared authorized resources

The system SHALL expose one composed server-authoritative resource view for a
roster character. Players SHALL edit their own current resources; staff SHALL
correct resources. Every committed change SHALL include an atomic audit entry.

#### Scenario: Unauthorized character edit
- **WHEN** a player submits an edit for another player's character
- **THEN** the server rejects it without resource or audit mutations

#### Scenario: Staff correction
- **WHEN** verified staff correct a character's resources
- **THEN** the server records the correction and actor with before/after values

### Requirement: Roll effects commit once

The system SHALL persist authorized roll outcomes and their resource effects
atomically and SHALL return the same recorded outcome on a valid operation retry.

#### Scenario: Reply fails after commit
- **WHEN** a roll commits but Discord delivery fails and the operation is retried
- **THEN** the same result is returned with no repeated resource charge

#### Scenario: Remorse resolves
- **WHEN** a valid Remorse roll commits
- **THEN** Stains clear and a failed roll applies the approved Humanity loss

### Requirement: Concurrent edits preserve state

The system SHALL reject stale resource edits and prevent sheet writes from
silently overwriting resource effects or unrelated approved sheet values.

#### Scenario: Two clients edit the same revision
- **WHEN** web and Discord submit changes against the same revision
- **THEN** at most one commits and the other receives fresh state for reconciliation

### Requirement: Explicit setup and approved rules

The system SHALL require explicit setup for unknown current resources and SHALL
apply owner-approved eligibility and bounds. Missing data SHALL NOT silently
become an empty resource track. Blood Potency automation SHALL distinguish
applicable Rouse purposes as required by the owner's ruling.

#### Scenario: Missing current resources
- **WHEN** a resource-changing roll targets an uninitialized character
- **THEN** the system requests setup without rolling or changing resources

### Requirement: Humanity edits require staff

The system SHALL refuse direct player Humanity changes in both the web resource
form and bot API. Humanity increases through approved XP purchases and Humanity
loss from Remorse SHALL continue to work. Verified staff SHALL correct Humanity.

#### Scenario: Player submits a changed Humanity value
- **WHEN** a player changes Humanity through a resource edit, including a forged form
- **THEN** the server refuses the entire operation without changing state

#### Scenario: Staff corrects Humanity
- **WHEN** verified staff submit a resource edit with corrected Humanity
- **THEN** the correction commits with its audit and sheet changelog entry
