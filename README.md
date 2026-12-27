# Delivery Director

Use Delivery Director when a fix takes several attempts. Give it a starting build, a repeatable test case and a target. It keeps a scorecard for each round and tracks which version the worker started from, which performed best and which passed review for delivery. The skill works without AICG.

## Try it

> Use $delivery-director to supervise the next export fix. Preserve the current export. Compare the same records before and after each attempt. Stop if the reconciliation target has stalled.

> 用 delivery-director 盯住这次导出修复。每轮用同一批订单核对漏单数和金额差异，保留原版和成绩最好的版本，连续没有改善就停下来。

If an export misses fewer orders but changes the total amount, the scorecard should show both results. The reviewer can then explain why that version needs more work.

## Install with npm

From the project root, use Bash or zsh to install the package and copy it from `node_modules` into the skill directory your client reads. This example uses `.agents/skills` and stops before copying if the skill folder already exists.

```sh
npm install --save-dev delivery-director &&
mkdir -p .agents/skills &&
mkdir .agents/skills/delivery-director &&
cp -R node_modules/delivery-director/. .agents/skills/delivery-director/ &&
grep -Fx 'name: delivery-director' .agents/skills/delivery-director/SKILL.md
```

The last command prints `name: delivery-director` when the entry file is in place. Open a new session in this project and check that your client lists `delivery-director` before trying a prompt.

## Install with Git instead

For a project that discovers skills under `.agents/skills`, run this from the project root.

```sh
mkdir -p .agents/skills
git clone https://github.com/yumarea/delivery-director.git .agents/skills/delivery-director
```

## Supervise a round

The skill uses Markdown and JSON files. The optional Python helper and tests use the standard library.

Choose a worker in the current session, a separate thread, or another tool. Use only the capabilities and permissions available in the host. A user can stop the campaign at any time. The skill does not install a scheduler, grant access to another tool, or publish artifacts.

The director records the starting data, issues an identifiable brief, checks the worker's acknowledgement and independently reviews the result. A smaller missing-record count may be useful progress. Check the actual business outcome before treating a build as ready for delivery.

Keep campaign records in the project's own verification area, outside the installed skill. See [the skill](SKILL.md) for routing and decisions, [the protocol](references/protocol.md) for handoff and recovery, and [the templates](assets/) for the files to keep.

## Verify the reference helper

Run these commands in the installed `delivery-director` folder or at the root of its Git checkout.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scripts/director_gate.py validate-baseline assets/BASELINE.template.json
```

Template validation checks structure. Populate real identities, criteria and evidence before using a campaign record. The helper evaluates supplied state. The host and operator remain responsible for actual message delivery, independent replay, timer cancellation and release authorization.
