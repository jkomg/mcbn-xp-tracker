## Purpose

Lets staff record which in-character Discord scenes belong to which plot, review
a plot's scenes in order, and turn a plot into a draft wiki page.

## ADDED Requirements

### Requirement: Plots are Discord roles named with a prefix
The system SHALL treat any Discord role whose name starts with the configured
plot prefix as a plot, and SHALL NOT require a plot to be registered anywhere
else before it is used.

#### Scenario: A new plot role is created
- **WHEN** staff create a role named with the plot prefix and start a scene under it
- **THEN** the scene is recorded under that plot with no other setup

#### Scenario: A role without the prefix
- **WHEN** staff try to start a scene under a role whose name does not start with the plot prefix
- **THEN** the system refuses and no scene is opened

#### Scenario: The prefix is changed
- **WHEN** staff change the plot prefix in Settings
- **THEN** roles are matched against the new prefix without redeploying the bot

#### Scenario: A plot role is renamed
- **WHEN** a plot role is renamed, keeping the prefix, and a scene is next started under it
- **THEN** the plot keeps its earlier scenes and is shown under the new name

### Requirement: Only staff can use plot scene commands
The system SHALL allow `/scene start`, `/scene end` and every `/plot` subcommand
only to members holding a Storyteller, System Helper, Moderator or Administrator
role.

#### Scenario: A player runs a staff command
- **WHEN** a member with none of the staff roles runs `/scene start`, `/scene end` or any `/plot` subcommand
- **THEN** the system refuses privately and changes nothing

#### Scenario: A player uses scene request
- **WHEN** a player runs `/scene request`
- **THEN** it behaves as it did before this change

### Requirement: Staff open a scene in a channel or thread
The system SHALL open a scene in the channel or thread where staff run
`/scene start`, recorded under every plot named in the command.

#### Scenario: Starting a scene in a plain channel
- **WHEN** staff run `/scene start` with one plot in a channel that has no open scene
- **THEN** a scene is opened under that plot, a visible marker is posted in the channel, and the scene starts at that marker

#### Scenario: Starting a scene in a thread
- **WHEN** staff run `/scene start` in a thread that has no open scene
- **THEN** the scene starts at the thread's first message, wherever in the thread the command was run

#### Scenario: The thread's history cannot be read
- **WHEN** staff run `/scene start` in a thread whose first message the bot cannot read
- **THEN** nothing is recorded and staff are told

#### Scenario: Starting a scene under several plots
- **WHEN** staff run `/scene start` naming more than one plot
- **THEN** one scene is opened and it appears under each of those plots

### Requirement: A channel or thread holds one open scene
The system SHALL keep at most one open scene per channel or thread, including
when two start commands arrive at once.

#### Scenario: Starting again with a new plot while a scene is open
- **WHEN** staff run `/scene start` with a plot the open scene is not under
- **THEN** that plot is added to the open scene, its start is unchanged, and no second scene is created

#### Scenario: Starting again with the same plot
- **WHEN** staff run `/scene start` with a plot the open scene is already under
- **THEN** nothing changes and staff are told the scene is already open

#### Scenario: Two staff start at the same moment
- **WHEN** two `/scene start` commands for the same channel arrive together
- **THEN** exactly one scene is open afterwards, under the plots from both commands

### Requirement: Staff close a scene
The system SHALL close the open scene in the channel or thread where staff run
`/scene end`, recording where it ended and who took part.

#### Scenario: Ending an open scene
- **WHEN** staff run `/scene end` in a channel with an open scene
- **THEN** the scene is closed, a visible marker is posted, and the scene ends at that marker

#### Scenario: Participants are recorded
- **WHEN** a scene is closed
- **THEN** every distinct person who posted between its start and end is recorded as a participant, and bots are not

#### Scenario: Ending with no open scene
- **WHEN** staff run `/scene end` in a channel with no open scene
- **THEN** the system says so and changes nothing

#### Scenario: The history cannot be read
- **WHEN** staff run `/scene end` and the bot cannot read the channel's history
- **THEN** the scene stays open and staff are told

#### Scenario: The scene is replaced while it is being ended
- **WHEN** after `/scene end` has looked up and bound an open scene, that scene is closed and a new one opened before the close is recorded
- **THEN** the new scene stays open and staff are told

#### Scenario: A scene too long to read in full
- **WHEN** a scene holds more messages than the bot will read at close
- **THEN** the scene still closes, with the participants found so far, and staff are told the list may be incomplete

### Requirement: Open scenes survive a bot restart
The system SHALL keep an open scene open across bot restarts and redeploys.

#### Scenario: The bot restarts mid-scene
- **WHEN** the bot restarts while a scene is open and staff later run `/scene end`
- **THEN** the scene closes normally, with participants from its whole span

### Requirement: Staff can list plots
The system SHALL show staff every plot role with the number of scenes recorded
under it.

#### Scenario: Listing plots
- **WHEN** staff run `/plot list`
- **THEN** every role with the plot prefix is listed with its scene count, including plots with no scenes yet

### Requirement: Staff can view a plot's timeline
The system SHALL show staff a plot's scenes in the order they were opened, each
with a link to where it started, its status, and its participants.

#### Scenario: A plot with open and closed scenes
- **WHEN** staff run `/plot timeline` for a plot
- **THEN** its scenes are listed oldest first, each marked open or closed, with a jump link and, for closed scenes, the participants

#### Scenario: A plot with no scenes
- **WHEN** staff run `/plot timeline` for a plot with no scenes
- **THEN** the system says the plot has no scenes yet

#### Scenario: A scene under two plots
- **WHEN** a scene was started under two plots
- **THEN** it appears in the timeline of each

### Requirement: Staff can export a plot to a draft wiki page
The system SHALL write a plot's scenes, in order, with their dates, participants,
jump links and message text, to a wiki page that only staff can see until staff
publish it.

#### Scenario: First export
- **WHEN** staff run `/plot export` for a plot with no wiki page
- **THEN** a draft wiki page is created for the plot and staff are given its link

#### Scenario: Exporting again
- **WHEN** staff run `/plot export` for a plot that already has a page
- **THEN** the page's content is replaced with the current export and its published or draft status is left as staff set it

#### Scenario: The page is locked
- **WHEN** staff run `/plot export` for a plot whose wiki page is sync-locked
- **THEN** the page is not changed and staff are told to unlock it to export again

#### Scenario: A scene is still open
- **WHEN** an exported plot has an open scene
- **THEN** that scene is included up to its latest message and marked as ongoing

#### Scenario: A scene's channel is gone
- **WHEN** a scene's channel or thread can no longer be read
- **THEN** the scene is still listed with its dates and participants, and marked as having no text available
