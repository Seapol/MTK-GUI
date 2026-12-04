# FCT Message

The `Message` category pauses the run and asks the operator for a
verdict, either as a GUI dialog (`ok` / `yesno` / `gostop`) or as the
same dialog preceded by a wait on a console channel (`*_console`). The
close-window (X) answer is fixed by the engine.

## Message

### ok — OK notice {#fct-message-ok}

**What it does**

Show the operator a non-modal OK notice and record a PASS when it is
acknowledged.

**Fields**

The message body.

**Pass / Fail / Error**

OK — or closing the window (X) — is a PASS. There is no fail answer for
this dialog.

**Failure you will actually see**

Nothing fails on its own; an unresolved OK notice simply leaves the run
waiting.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### yesno — Yes / No question {#fct-message-yesno}

**What it does**

Ask the operator a Yes / No question and record the answer as the
verdict.

**Fields**

The message body.

**Pass / Fail / Error**

Yes is a PASS. No is a FAIL — the DUT did not satisfy the check.
Closing the window (X) is a FAIL.

**Failure you will actually see**

The row lands in FAIL when the operator answers No or closes the dialog.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### gostop — Go / Stop gate {#fct-message-gostop}

**What it does**

Put a Go / Stop gate in the run and stop the whole run immediately when
the operator answers Stop.

**Fields**

The message body.

**Pass / Fail / Error**

Go is a PASS. Stop is a FAIL and aborts the run at once. Closing the
window (X) counts as Stop.

**Failure you will actually see**

The run stops at the gate and the Overall Result records the abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [20. Standard Operations](20_standard_operations.md).

### ok_console — OK notice after a console wait {#fct-message-ok_console}

**What it does**

Wait for the expected message on a console channel, then show the
operator an OK notice.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

OK — or closing the window (X) — is a PASS. The wait itself follows the
console rule: no reply at all is an ERROR, a reply without the expected
pattern is a FAIL.

**Failure you will actually see**

`Error` when the channel is silent, `FAIL` when it answered but not
with the expected pattern.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### yesno_console — Yes / No after a console wait {#fct-message-yesno_console}

**What it does**

Wait for the expected message on a console channel, then ask the
operator a Yes / No question.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

Yes is a PASS. No is a FAIL — the DUT did not satisfy the check.
Closing the window (X) is a FAIL. The wait itself follows the console
rule: no reply at all is an ERROR.

**Failure you will actually see**

`Error` when the channel is silent, `FAIL` when the operator answers No
or closes the dialog.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### gostop_console — Go / Stop after a console wait {#fct-message-gostop_console}

**What it does**

Wait for the expected message on a console channel, then put a Go /
Stop gate in the run.

**Fields**

The channel, the wait-for pattern, and the message body.

**Pass / Fail / Error**

Go is a PASS. Stop is a FAIL and aborts the run at once. Closing the
window (X) counts as Stop. The wait itself follows the console rule: no
reply at all is an ERROR.

**Failure you will actually see**

`Error` when the channel is silent; otherwise the run stops at the gate
and the Overall Result records the abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).
