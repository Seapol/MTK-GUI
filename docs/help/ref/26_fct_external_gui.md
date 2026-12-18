# FCT External GUI

The `ExternalGui` category hands one check to a third-party tool or to
the operator: the flash row can launch the flash GUI, the test row asks
for a Yes / No verdict. A negative answer is a FAIL and aborts the run
immediately.

## ExternalGui

### flash — Third-party flash GUI {#fct-externalgui-flash}

**What it does**

Open the third-party flash tool for one firmware slot and ask the
operator for a Go / Stop verdict.

**Fields**

The stored firmware slot (`fat` or `oobe`, edited through the
read-only step data / the source plan), the tool path
(`Tool / GUI path` with `Browse`), and the operator prompt.
The step waits for the operator forever (timeout 0).

**Pass / Fail / Error**

Go is a PASS. Stop is a FAIL and aborts the run at once — the flash did
not succeed on the DUT. A tool that cannot be launched is a FAIL
(`flash GUI launch failed: <detail>`), not an ERROR.

**Failure you will actually see**

`Flash Tool Path is not configured for this manual ExternalGui.flash
row` or `flash GUI launch failed: <detail>`; otherwise the run stops at
the flash step and the Overall Result records the abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### test — External test GUI {#fct-externalgui-test}

**What it does**

Ask the operator for a Yes / No verdict on a check run outside MTK.
This row does not launch a tool itself; the operator runs the external
check and answers the dialog.

**Fields**

The operator prompt. A Tool / GUI path may be stored on the row as
reference, but this row never launches it.

**Pass / Fail / Error**

Yes is a PASS. No is a FAIL and aborts the run at once — the DUT did
not pass the external check. There is no launch step, so a tool path
cannot turn this row into an ERROR.

**Failure you will actually see**

The run stops at the external step and the Overall Result records the
abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).
