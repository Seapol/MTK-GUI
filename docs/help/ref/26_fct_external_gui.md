# FCT External GUI

The `ExternalGui` category launches a third-party tool and asks the
operator to judge its outcome with a Go / Stop or Yes / No dialog. A
negative answer is a FAIL and aborts the run immediately.

## ExternalGui

### flash — Third-party flash GUI {#fct-externalgui-flash}

**What it does**

Open the third-party flash tool for one firmware slot and ask the
operator for a Go / Stop verdict.

**Fields**

The slot (`fat` or `oobe`), the tool path, and the operator prompt.
The step waits for the operator forever (timeout 0).

**Pass / Fail / Error**

Go is a PASS. Stop is a FAIL and aborts the run at once — the flash did
not succeed on the DUT. A tool that cannot be launched is an ERROR on
the platform side.

**Failure you will actually see**

The run stops at the flash step and the Overall Result records the
abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### test — External test GUI {#fct-externalgui-test}

**What it does**

Open an external test tool and ask the operator for a Yes / No verdict.

**Fields**

The tool path and the operator prompt.

**Pass / Fail / Error**

Yes is a PASS. No is a FAIL and aborts the run at once — the DUT did
not pass the external check. A tool that cannot be launched is an ERROR
on the platform side.

**Failure you will actually see**

The run stops at the external step and the Overall Result records the
abort.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [16. Example Build of FCT Test Case](../16_example_fct.md).
