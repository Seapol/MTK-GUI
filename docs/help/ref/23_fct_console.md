# FCT Console

The `Console` category drives a DUT or host shell over a channel: write
a command, wait for a pattern, then judge the accumulated buffer with
the pass / fail keyword lists.

## Console

### serial — Serial console exchange {#fct-console-serial}

**What it does**

Send a command over a serial channel and judge the DUT's reply.

**Fields**

The `Channel` (`ser1` …), the three stages `Wait` / `Send` / `Capture`
with their own enable flags and timeouts, and the `Expect pass` /
`Expect fail` keyword lists (one keyword per line or comma-separated;
`Regex keywords` applies the same mode to both).

**Pass / Fail / Error**

A hit on `Expect pass` is a PASS. A hit on `Expect fail` wins
immediately and is a FAIL. `Expect fail` alone returns PASS when the
capture timeout expires without a hit. A Wait / Send / Capture timeout
is a FAIL, never a PASS. A missing channel is a platform ERROR. Capture
enabled with neither list is refused by `Lock & Next`.

**Failure you will actually see**

`FAIL` with the timeout or the unwanted keyword; `ERROR` only when the
channel cannot be driven.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### ssh — SSH console exchange {#fct-console-ssh}

**What it does**

Send a command over an SSH channel and judge the DUT's reply.

**Fields**

The SSH `Channel` (`ssh1` …), the `Wait` / `Send` / `Capture` stages
with their own enable flags and timeouts, and the `Expect pass` /
`Expect fail` keyword lists.

**Pass / Fail / Error**

The same capture rules as the serial row: a pass hit is PASS, a fail hit
is FAIL immediately, a fail-only capture passes when its timeout expires
without a hit, and any Wait / Send / Capture timeout is a FAIL. A
connection that cannot be made (missing host, refused auth) is a
platform ERROR.

**Failure you will actually see**

`FAIL` on a timed-out stage or unwanted keyword; `ERROR` when the SSH
channel cannot be opened or driven.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### cli — Host command line {#fct-console-cli}

**What it does**

Run a command on the host PC shell and judge its output, for the host
side of a test (a server, a build, a tool).

**Fields**

`Command`, the working directory with `Browse`, the idle timeout
(restarts on every new line of output; the Node 03 default is 60 s), and
the `Capture` stage with the `Expect pass` / `Expect fail` lists. There
is no `Wait` stage.

**Pass / Fail / Error**

With a `Capture` judge, a pass hit is PASS and a fail hit is FAIL. With
no judge the exit code decides: `0` is DONE, non-zero is FAIL
(`command failed`). A timeout (total or idle) is a FAIL. A blank
command is a platform ERROR (`Console.cli row: no command configured`).

**Failure you will actually see**

`FAIL` on a non-zero exit code, a timeout or an unwanted keyword;
`ERROR` only when the row carries no command at all.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).
