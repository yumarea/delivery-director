# Delivery Director

An Agent Skill for supervising work over several attempts. It separates the version a worker actually started from, the best experiment, and the version cleared for delivery.

## Install

Clone the repository into your client's skills directory. For a project that discovers skills under `.agents/skills`, run this from the project root.

```sh
mkdir -p .agents/skills
git clone https://github.com/yumarea/delivery-director.git .agents/skills/delivery-director
```

For a project using npm, you can also install the skill from the registry.

```sh
npm install --save-dev delivery-director
mkdir -p .agents/skills
cp -R node_modules/delivery-director .agents/skills/delivery-director
```

Open a new session and check that `delivery-director` is available. The skill uses Markdown and JSON files. The optional Python helper and tests use the standard library.

## Try it

> Use $delivery-director to supervise the next export fix. Preserve the current export. Compare the same records before and after each attempt. Stop if the reconciliation target has stalled.

Choose a worker in the current session, a separate thread, or another tool. Use only the capabilities and permissions available in the host. A user can stop the campaign at any time. The skill does not install a scheduler, grant access to another tool, or publish artifacts.

The director records the starting data, issues an identifiable brief, checks the worker's acknowledgement and independently reviews the result. A smaller missing-record count may be useful progress. Check the actual business outcome before treating a build as ready for delivery.

Keep campaign records in the project's own verification area, outside the installed skill. See [the skill](SKILL.md) for routing and decisions, [the protocol](references/protocol.md) for handoff and recovery, and [the templates](assets/) for the files to keep.

## Verify the reference helper

Run these commands from the repository root.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scripts/director_gate.py validate-baseline assets/BASELINE.template.json
```

Template validation checks structure. Populate real identities, criteria and evidence before using a campaign record. The helper evaluates supplied state. The host and operator remain responsible for actual message delivery, independent replay, timer cancellation and release authorization.
