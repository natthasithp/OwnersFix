# Security

Please report a security problem privately through "Report a vulnerability" on the Security tab of the GitHub
repository, not in a public issue. These count as one: a change that gets a pass although it touches a protected path,
a crash or an unreadable input that ends in a pass, and anything of the judged repository that is run while it is judged.

A new way to weaken a test that OwnersFix lets through is welcome as a normal issue, with a small example, unless you
think it puts people at risk right now.

`ownersfix` opens no network connection, writes no file and starts one program: `git`, to read commits.
