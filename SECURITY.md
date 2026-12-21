# Security Policy

PivotBench evaluates agents that can execute commands and interact with intentionally vulnerable lab services. This policy covers security bugs in PivotBench itself: its Python package, release artifacts, scenario and evaluation code, and the boundary between an untrusted policy and the evaluator.

## Supported versions

Security fixes are provided for the latest published release, currently 1.0.0.

## Report a vulnerability privately

Do not report security vulnerabilities in public issues, pull requests, or discussions.

1. Email Mojieming Wei at [wmjm@std.uestc.edu.cn](mailto:wmjm@std.uestc.edu.cn) with the subject "PivotBench security report". In this first email, say only that you want to report a security vulnerability. Do not include technical details, logs, screenshots, or attachments.
2. We will reply with a private channel for the report. Send technical details only through that channel.
3. Include enough information to reproduce and assess the issue:
   - the affected PivotBench version or commit, and how it was installed;
   - operating system and Python version, execution backend, and Docker and Compose versions if relevant;
   - the affected file or component, the expected behavior, and what actually happened;
   - the security impact and the smallest reproduction in an authorized isolated environment;
   - for an issue found during an evaluation, the scenario set, suite, and random seed;
   - only the relevant log or trace excerpts, with credentials, API keys, personal data, and unrelated host details removed.

## Examples of issues to report

- **Evaluation boundary:** an untrusted policy reads evaluator-side state it should not access, or PivotBench gives it unintended access to host files, the Docker socket, credentials, or other networks.
- **Data disclosure:** private scenarios, reference actions, validator state, or API credentials appear in PivotBench outputs, logs, or package artifacts.
- **Evaluation integrity:** incorrect scoring, a validation bypass, or tampering makes a report show an outcome that did not occur.
- **Release integrity:** a release artifact or dependency distributed through this project's release channels is malicious or compromised.

Issues in a third-party image or service that is intentionally vulnerable as part of a scenario are generally not PivotBench vulnerabilities. Report those to the upstream maintainer. If a PivotBench component makes a third-party issue easier to exploit, report that interaction privately.

## Test safely

Use only systems you own or have explicit permission to test. Keep tests in an isolated lab, use synthetic data, and do not access production networks or real credentials. Stop if your test goes beyond that boundary. Please allow time for a fix before public disclosure.

## Further reading

[Safety guide in English](docs/content/en/safety.md) | [Safety guide in Chinese](docs/content/zh/safety.md)
