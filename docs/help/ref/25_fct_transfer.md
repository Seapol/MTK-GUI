# FCT Transfer

The `Transfer` category moves files between the host and the DUT, over
SSH SFTP or over a serial channel. Each row names a local and a remote
path; the medium decides which channel it needs.

## Transfer

### sftp_put — Push a file over SFTP {#fct-transfer-sftp_put}

**What it does**

Copy a file from the host to the DUT over SSH SFTP.

**Fields**

The local path, the remote path, and the SSH channel (or station SSH
settings) the copy uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the remote path
or DUT is wrong is a FAIL — the DUT is faulty. An SSH or SFTP connection
that cannot be made is an ERROR on the platform side.

**Failure you will actually see**

The row reports the copy failure; a connection problem is an ERROR, a
remote-side problem a FAIL.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### sftp_get — Pull a file over SFTP {#fct-transfer-sftp_get}

**What it does**

Copy a file from the DUT to the host over SSH SFTP, optionally removing
the remote copy afterwards.

**Fields**

The local path, the remote path, and the SSH channel (or station SSH
settings) the copy uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the remote file
or DUT is wrong is a FAIL — the DUT is faulty. An SSH or SFTP connection
that cannot be made is an ERROR on the platform side.

**Failure you will actually see**

The row reports the copy failure; a connection problem is an ERROR, a
remote-side problem a FAIL.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### serial_put — Push a file over serial {#fct-transfer-serial_put}

**What it does**

Copy a file from the host to the DUT over a serial channel.

**Fields**

The local path, the remote path, and the serial channel the transfer
uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the DUT side did
not receive it is a FAIL. A serial channel that is not bound is an
ERROR — it never falls back to another medium.

**Failure you will actually see**

The row is an ERROR when no serial console is bound, a FAIL when the
transfer itself does not complete.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).

### serial_pull — Pull a file over serial {#fct-transfer-serial_pull}

**What it does**

Copy a file from the DUT to the host over a serial channel, then delete
the remote copy.

**Fields**

The local path, the remote path, and the serial channel the transfer
uses.

**Pass / Fail / Error**

A completed copy is a PASS. A copy that fails because the DUT side did
not send it is a FAIL. A serial channel that is not bound is an ERROR —
it never falls back to another medium.

**Failure you will actually see**

The row is an ERROR when no serial console is bound, a FAIL when the
transfer itself does not complete.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [10. Console](../10_console.md).
