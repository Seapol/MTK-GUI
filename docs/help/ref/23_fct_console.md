# FCT Console

The `Console` category drives a DUT or host shell over a channel: write
a command, wait for a pattern, then judge the accumulated buffer with
the pass / fail keyword lists.

## Console

### serial — Serial console exchange {#fct-console-serial}

**What it does**

Send a command over a serial channel and judge the DUT's reply.

**Fields**

The serial channel that runs the command, the command sent, the
wait-for pattern, and the `Expect pass` / `Expect fail` keyword lists.

**Pass / Fail / Error**

The expected keyword arriving is a PASS. A reply without the expected
keyword is a FAIL — the DUT is faulty. No reply at all before the
timeout is an ERROR on the platform side.

**Failure you will actually see**

`Error` when the DUT is silent, `FAIL` when it answered but not with
the expected text.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### ssh — SSH console exchange {#fct-console-ssh}

**What it does**

Send a command over an SSH channel and judge the DUT's reply.

**Fields**

The SSH channel that runs the command, the command sent, the wait-for
pattern, and the `Expect pass` / `Expect fail` keyword lists.

**Pass / Fail / Error**

The expected keyword arriving is a PASS. A reply without the expected
keyword is a FAIL — the DUT is faulty. No reply at all before the
timeout, or an SSH connection that cannot be made, is an ERROR on the
platform side.

**Failure you will actually see**

`Error` when the channel is unreachable or silent, `FAIL` when it
answered but not with the expected text.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### cli — Host command line {#fct-console-cli}

**What it does**

Run a command on the host PC shell and judge its output, for the host
side of a test (a server, a build, a tool).

**Fields**

The host command line, the wait-for pattern, and the `Expect pass` /
`Expect fail` keyword lists.

**Pass / Fail / Error**

The expected keyword arriving is a PASS. Output without the expected
keyword is a FAIL — the DUT side did not satisfy the check. No output
at all before the timeout, or a command that cannot run, is an ERROR on
the platform side.

**Failure you will actually see**

`Error` when the command is missing or produces nothing, `FAIL` when it
ran but not with the expected text.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).
